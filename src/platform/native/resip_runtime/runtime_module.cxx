/*
 * Inhouse-IMS-AS — Copyright 2026 Dolan Shu <dolan.d.shu@gmail.com>, Apache-2.0
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 */

#define PY_SSIZE_T_CLEAN
#include <Python.h>

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cctype>
#include <cstring>
#include <iostream>
#include <sys/socket.h>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <map>
#include <unordered_map>
#include <utility>
#include <vector>

#include <openssl/evp.h>
#include <openssl/ssl.h>
#include <openssl/x509.h>

#include "resip/stack/MessageDecorator.hxx"
#include "resip/stack/Contents.hxx"
#include "resip/stack/Helper.hxx"
#include "resip/stack/SecurityTypes.hxx"
#include "resip/stack/ssl/Security.hxx"
#include "resip/stack/ssl/TlsBaseTransport.hxx"
#include "resip/stack/Headers.hxx"
#include "resip/stack/MethodTypes.hxx"
#include "resip/stack/NameAddr.hxx"
#include "resip/stack/SdpContents.hxx"
#include "resip/stack/SendData.hxx"
#include "resip/stack/SipMessage.hxx"
#include "resip/stack/SipStack.hxx"
#include "resip/stack/Tuple.hxx"
#include "resip/stack/ConnectionBase.hxx"
#include "resip/stack/Transport.hxx"
#include "resip/stack/Uri.hxx"
#include "resip/dum/AppDialog.hxx"
#include "resip/dum/AppDialogSet.hxx"
#include "resip/dum/AppDialogSetFactory.hxx"
#include "resip/dum/DialogUsageManager.hxx"
#include "resip/dum/InviteSessionHandler.hxx"
#include "resip/dum/MasterProfile.hxx"
#include "resip/dum/ClientInviteSession.hxx"
#include "resip/dum/ServerInviteSession.hxx"
#include "rutil/Data.hxx"
#include "rutil/DataStream.hxx"
#include "rutil/Log.hxx"

using namespace resip;

// A mixed UDP/TCP/TLS stack advertises one Contact. In-dialog requests follow
// that Contact once the last Route is popped, so a TLS dialog must name the
// TLS port or the next hop opens TLS against the cleartext listener.
class TransportContactDecorator : public MessageDecorator
{
public:
   void decorateMessage(SipMessage& message, const Tuple& source, const Tuple&,
                        const Data&) override
   {
      if (!message.isResponse() || !message.exists(h_Contacts) ||
          message.header(h_Contacts).empty() || source.getType() != TLS || source.getPort() <= 0)
      {
         return;
      }
      Uri& uri = message.header(h_Contacts).front().uri();
      mSaved = uri;
      mRewritten = true;
      uri.scheme() = "sips";
      uri.port() = source.getPort();
      if (uri.exists(p_transport))
      {
         uri.remove(p_transport);
      }
   }

   void rollbackMessage(SipMessage& message) override
   {
      if (!mRewritten || !message.exists(h_Contacts) || message.header(h_Contacts).empty())
      {
         return;
      }
      message.header(h_Contacts).front().uri() = mSaved;
      mRewritten = false;
   }

   MessageDecorator* clone() const override { return new TransportContactDecorator(); }

private:
   Uri mSaved;
   bool mRewritten{false};
};

namespace
{

constexpr const char* kCapsuleName = "as_platform._resip_runtime.ListenerState";

// See ADR-0029 decision 8 (E19): the forward final response that waits for the
// out-term leg MUST land within the upstream UAC's Timer F (64*T1 ~= 32 s,
// RFC 3261 §17.1.2.2; RFC 3311 §5.3 timeout case). The bridge deadline is the
// conservative half (16 s, retransmission margin included), so the mapped
// final response is sent by this side before the UAC's own timeout can tear
// the dialog down. Status: 500 without Retry-After — the relay could not
// obtain the answer (session parameters stay unchanged, RFC 3311 §5.3); a 408
// is never sent for a non-INVITE (RFC 4320 §4.2).
constexpr std::chrono::seconds kInTermRelayAnswerDeadline{16};

struct InviteCallbackResult
{
   int statusCode{500};
   std::string routeTarget;
   bool forwardOutbound{false};
};

class MinimalInviteSessionHandler;

struct TransportConfig
{
   bool enableUdp{true};
   bool enableTcp{false};
   bool enableTls{false};
   bool tlsOnly{false};
   bool requireClientCertificate{false};
   bool requestClientCertificate{false};
   bool acceptAllInvites{false};
   bool earlyCancelHarness{false};
   std::string certificatePath;
   std::string privateKeyPath;
   std::string caPath;
   std::string bindAddress{"127.0.0.1"};
   std::string advertisedAddress{"127.0.0.1"};
   int udpPort{0};
   int tcpPort{0};
   int tlsPort{0};
};

struct ListenerState
{
   explicit ListenerState(PyObject* callbackValue) : callback(callbackValue) {}

   PyObject* callback;
   PyObject* establishedCallback{nullptr};
   PyObject* terminatedCallback{nullptr};
   // See ADR-0031: structured per-occurrence event callback; the product event
   // path for call-scoped occurrences (stdout keeps lifecycle lines only).
   PyObject* eventCallback{nullptr};
   std::thread worker;
   std::atomic<bool> stopRequested{false};
   std::atomic<bool> reloadCertificatesRequested{false};
   int serverPort{0};
   int tcpPort{0};
   int tlsPort{0};
   SipStack* stack{nullptr};
   TransportConfig transportConfig;

   mutable std::mutex fingerprintMutex;
   std::unordered_map<FlowKey, std::string> peerFingerprints;
   std::unordered_map<std::string, std::string> peerFingerprintsByEndpoint;

   // See ADR-0031: the wire-boundary capture handler needs the cross-leg
   // Call-ID correlation to fill both ids on wire events; the DUM handler
   // registers both directions when it forwards (INVITE-SENT time).
   mutable std::mutex correlationMutex;
   std::unordered_map<std::string, std::string> inboundForOutboundCallId;
   std::unordered_map<std::string, std::string> outboundForInboundCallId;

   // See ADR-0030: the transmitted outbound INVITE (with the stack-assigned
   // Via branch) plus its resolved destination, captured at the transport
   // boundary; the Calling-state CANCEL forward raw-sends the CANCEL built
   // from it (the stack refuses TU CANCELs while the INVITE transaction is in
   // Calling state — TransactionState.cxx L336).
   struct WireInviteCapture
   {
      std::shared_ptr<SipMessage> invite;
      Tuple destination;
      TransportType transport{UDP};
   };
   mutable std::mutex wireMutex;
   std::unordered_map<std::string, WireInviteCapture> wireInvitesByCallId;

   Transport* udpTransport{nullptr};
   Transport* tcpTransport{nullptr};
   Transport* tlsTransport{nullptr};

   std::mutex mutex;
   std::condition_variable readyCondition;
   bool ready{false};
   std::string startupError;
   std::string workerError;
   MinimalInviteSessionHandler* sessionHandler{nullptr};

   void storePeerFingerprint(FlowKey flowKey,
                           const std::string& endpointKey,
                           const std::string& fingerprint)
   {
      if (fingerprint.empty())
      {
         return;
      }
      std::lock_guard<std::mutex> lock(fingerprintMutex);
      peerFingerprints[flowKey] = fingerprint;
      if (!endpointKey.empty())
      {
         peerFingerprintsByEndpoint[endpointKey] = fingerprint;
      }
      static constexpr std::size_t kMaxPeerFingerprints = 2048;
      // See ADR-0019: no native transport-close callback is wired, so entries
      // are reaped here by cap eviction (dialog-end cleanup is Python-side).
      while (peerFingerprints.size() > kMaxPeerFingerprints && !peerFingerprints.empty())
      {
         peerFingerprints.erase(peerFingerprints.begin());
      }
      while (peerFingerprintsByEndpoint.size() > kMaxPeerFingerprints &&
             !peerFingerprintsByEndpoint.empty())
      {
         peerFingerprintsByEndpoint.erase(peerFingerprintsByEndpoint.begin());
      }
   }

   std::string lookupPeerFingerprint(FlowKey flowKey, const std::string& endpointKey) const
   {
      std::lock_guard<std::mutex> lock(fingerprintMutex);
      const auto found = peerFingerprints.find(flowKey);
      if (found != peerFingerprints.end())
      {
         return found->second;
      }
      const auto endpointFound = peerFingerprintsByEndpoint.find(endpointKey);
      if (endpointFound != peerFingerprintsByEndpoint.end())
      {
         return endpointFound->second;
      }
      return {};
   }
};

std::string toHexLower(const unsigned char* data, size_t length)
{
   static constexpr char hexDigits[] = "0123456789abcdef";
   std::string encoded;
   encoded.reserve(length * 2);
   for (size_t index = 0; index < length; ++index)
   {
      encoded.push_back(hexDigits[(data[index] >> 4) & 0x0f]);
      encoded.push_back(hexDigits[data[index] & 0x0f]);
   }
   return encoded;
}

std::string certificateFingerprintSha256(X509* certificate)
{
   if (certificate == nullptr)
   {
      return {};
   }
   unsigned char* der = nullptr;
   const int derLength = i2d_X509(certificate, &der);
   if (derLength <= 0 || der == nullptr)
   {
      return {};
   }
   unsigned char digest[EVP_MAX_MD_SIZE];
   unsigned int digestLength = 0;
   if (EVP_Digest(der, static_cast<size_t>(derLength), digest, &digestLength, EVP_sha256(), nullptr) != 1)
   {
      OPENSSL_free(der);
      return {};
   }
   OPENSSL_free(der);
   return "sha256:" + toHexLower(digest, digestLength);
}

int listenerStateSslCtxExIndex()
{
   static int index = SSL_CTX_get_ex_new_index(0, nullptr, nullptr, nullptr, nullptr);
   return index;
}

void storePeerFingerprintFromCertificate(ListenerState* state, SSL* ssl, X509* certificate)
{
   if (state == nullptr || ssl == nullptr || certificate == nullptr)
   {
      return;
   }
   const std::string fingerprint = certificateFingerprintSha256(certificate);
   if (fingerprint.empty())
   {
      return;
   }

   ConnectionBase* connection = static_cast<ConnectionBase*>(SSL_get_ex_data(
      ssl, BaseSecurity::getResipConnectionExDataIdx()));
   FlowKey flowKey{};
   std::string endpointKey;
   if (connection != nullptr)
   {
      flowKey = connection->getFlowKey();
      const Tuple& who = connection->who();
      endpointKey =
         std::string(Tuple::inet_ntop(who).c_str()) + ":" + std::to_string(who.getPort());
   }
   else
   {
      const int fd = SSL_get_fd(ssl);
      if (fd >= 0)
      {
         sockaddr_storage peerAddress{};
         socklen_t peerLength = sizeof(peerAddress);
         if (getpeername(fd, reinterpret_cast<sockaddr*>(&peerAddress), &peerLength) == 0)
         {
            Tuple who(*reinterpret_cast<const sockaddr*>(&peerAddress), TLS);
            endpointKey =
               std::string(Tuple::inet_ntop(who).c_str()) + ":" + std::to_string(who.getPort());
         }
      }
   }
   if (!endpointKey.empty())
   {
      state->storePeerFingerprint(flowKey, endpointKey, fingerprint);
   }
}

extern "C" int peerFingerprintVerifyCallback(int preverifyOk, X509_STORE_CTX* context)
{
   ListenerState* state = nullptr;
   if (X509_STORE_CTX_get_error_depth(context) == 0)
   {
      SSL* ssl = static_cast<SSL*>(X509_STORE_CTX_get_ex_data(
         context, SSL_get_ex_data_X509_STORE_CTX_idx()));
      if (ssl != nullptr)
      {
         SSL_CTX* sslContext = SSL_get_SSL_CTX(ssl);
         state = static_cast<ListenerState*>(SSL_CTX_get_ex_data(
            sslContext, listenerStateSslCtxExIndex()));
         X509* certificate = X509_STORE_CTX_get_current_cert(context);
         if (state != nullptr && certificate != nullptr)
         {
            storePeerFingerprintFromCertificate(state, ssl, certificate);
         }
      }
   }
   if (state != nullptr && state->transportConfig.requireClientCertificate)
   {
      return preverifyOk;
   }
   return 1;
}

std::string transportLabel(const Tuple& source)
{
   std::string label = Tuple::toData(source.getType()).c_str();
   for (char& character : label)
   {
      character = static_cast<char>(std::tolower(static_cast<unsigned char>(character)));
   }
   return label;
}

bool parseTransportConfig(PyObject* configObject, TransportConfig& config)
{
   if (configObject == nullptr || configObject == Py_None)
   {
      return true;
   }
   if (!PyDict_Check(configObject))
   {
      PyErr_SetString(PyExc_TypeError, "transport config must be a dict");
      return false;
   }

   PyObject* enableUdp = PyDict_GetItemString(configObject, "enable_udp");
   if (enableUdp != nullptr)
   {
      config.enableUdp = PyObject_IsTrue(enableUdp) == 1;
   }
   PyObject* enableTcp = PyDict_GetItemString(configObject, "enable_tcp");
   if (enableTcp != nullptr)
   {
      config.enableTcp = PyObject_IsTrue(enableTcp) == 1;
   }
   PyObject* enableTls = PyDict_GetItemString(configObject, "enable_tls");
   if (enableTls != nullptr)
   {
      config.enableTls = PyObject_IsTrue(enableTls) == 1;
   }
   PyObject* tlsOnly = PyDict_GetItemString(configObject, "tls_only");
   if (tlsOnly != nullptr)
   {
      config.tlsOnly = PyObject_IsTrue(tlsOnly) == 1;
   }
   PyObject* requireClientCertificate =
      PyDict_GetItemString(configObject, "require_client_certificate");
   if (requireClientCertificate != nullptr)
   {
      config.requireClientCertificate = PyObject_IsTrue(requireClientCertificate) == 1;
   }
   PyObject* requestClientCertificate =
      PyDict_GetItemString(configObject, "request_client_certificate");
   if (requestClientCertificate != nullptr)
   {
      config.requestClientCertificate = PyObject_IsTrue(requestClientCertificate) == 1;
   }
   PyObject* acceptAllInvites = PyDict_GetItemString(configObject, "accept_all_invites");
   if (acceptAllInvites != nullptr)
   {
      config.acceptAllInvites = PyObject_IsTrue(acceptAllInvites) == 1;
   }
   PyObject* earlyCancelHarness = PyDict_GetItemString(configObject, "early_cancel_harness");
   if (earlyCancelHarness != nullptr)
   {
      config.earlyCancelHarness = PyObject_IsTrue(earlyCancelHarness) == 1;
   }

   auto readPath = [&](const char* key, std::string& target) -> bool {
      PyObject* value = PyDict_GetItemString(configObject, key);
      if (value == nullptr || value == Py_None)
      {
         target.clear();
         return true;
      }
      if (!PyUnicode_Check(value))
      {
         PyErr_SetString(PyExc_TypeError, "transport config path values must be str");
         return false;
      }
      const char* utf8 = PyUnicode_AsUTF8(value);
      if (utf8 == nullptr)
      {
         return false;
      }
      target = utf8;
      return true;
   };

   if (!readPath("certificate_path", config.certificatePath) ||
       !readPath("private_key_path", config.privateKeyPath) ||
       !readPath("ca_path", config.caPath))
   {
      return false;
   }

   auto readAddress = [&](const char* key, std::string& target) -> bool {
      PyObject* value = PyDict_GetItemString(configObject, key);
      if (value == nullptr || value == Py_None)
      {
         return true;
      }
      if (!PyUnicode_Check(value))
      {
         PyErr_SetString(PyExc_TypeError, "transport config address values must be str");
         return false;
      }
      const char* utf8 = PyUnicode_AsUTF8(value);
      if (utf8 == nullptr)
      {
         return false;
      }
      if (utf8[0] != '\0')
      {
         target = utf8;
      }
      return true;
   };

   if (!readAddress("bind_address", config.bindAddress) ||
       !readAddress("advertised_address", config.advertisedAddress))
   {
      return false;
   }

   auto readPort = [&](const char* key, int& target) -> bool {
      PyObject* value = PyDict_GetItemString(configObject, key);
      if (value == nullptr || value == Py_None)
      {
         return true;
      }
      if (!PyLong_Check(value))
      {
         PyErr_SetString(PyExc_TypeError, "transport config port values must be int");
         return false;
      }
      const long port = PyLong_AsLong(value);
      if (port < 0 || port > 65535)
      {
         PyErr_SetString(PyExc_ValueError, "transport config port out of range");
         return false;
      }
      target = static_cast<int>(port);
      return true;
   };
   if (!readPort("udp_port", config.udpPort) || !readPort("tcp_port", config.tcpPort) ||
       !readPort("tls_port", config.tlsPort))
   {
      return false;
   }
   if (PyDict_GetItemString(configObject, "advertised_address") == nullptr &&
       config.advertisedAddress == "127.0.0.1" && config.bindAddress != "127.0.0.1")
   {
      config.advertisedAddress = config.bindAddress;
   }
   return true;
}

int mapUpstreamFailureStatus(int downstreamStatus)
{
   switch (downstreamStatus)
   {
   case 408:
   case 480:
   case 486:
   case 503:
   case 504:
      return downstreamStatus;
   default:
      break;
   }
   if (downstreamStatus >= 400 && downstreamStatus <= 699)
   {
      return 502;
   }
   return 502;
}

std::string takePythonError()
{
   PyObject* type = nullptr;
   PyObject* value = nullptr;
   PyObject* traceback = nullptr;
   PyErr_Fetch(&type, &value, &traceback);
   PyErr_NormalizeException(&type, &value, &traceback);

   std::string message = "Python callback raised an exception";
   PyObject* text = PyObject_Str(value != nullptr ? value : type);
   if (text != nullptr)
   {
      const char* utf8 = PyUnicode_AsUTF8(text);
      if (utf8 != nullptr)
      {
         message = utf8;
      }
      else
      {
         PyErr_Clear();
      }
      Py_DECREF(text);
   }
   else
   {
      PyErr_Clear();
   }

   Py_XDECREF(type);
   Py_XDECREF(value);
   Py_XDECREF(traceback);
   PyErr_Clear();
   return message;
}

bool addDictItem(PyObject* dict, const char* key, PyObject* value)
{
   if (value == nullptr)
   {
      return false;
   }
   const int result = PyDict_SetItemString(dict, key, value);
   Py_DECREF(value);
   return result == 0;
}

PyObject* buildPeerDict(const Tuple& source, ListenerState* state)
{
   const std::string address = Tuple::inet_ntop(source).c_str();
   const int port = source.getPort();
   const std::string connectionId = address + ":" + std::to_string(port);
   const std::string transport = transportLabel(source);
   std::string fingerprint;
   if (state != nullptr)
   {
      fingerprint = state->lookupPeerFingerprint(source.getFlowKey(), connectionId);
   }
   PyObject* dict = PyDict_New();
   if (dict == nullptr)
   {
      return nullptr;
   }
   PyObject* certificateId = Py_None;
   if (!fingerprint.empty())
   {
      certificateId = PyUnicode_FromString(fingerprint.c_str());
   }
   else
   {
      Py_INCREF(Py_None);
   }
   const bool ok = addDictItem(dict, "address", PyUnicode_FromString(address.c_str())) &&
                 addDictItem(dict, "port", PyLong_FromLong(port)) &&
                 addDictItem(dict, "connection_id", PyUnicode_FromString(connectionId.c_str())) &&
                 addDictItem(dict, "transport", PyUnicode_FromString(transport.c_str())) &&
                 addDictItem(dict, "certificate_id", certificateId);
   if (!ok)
   {
      Py_DECREF(dict);
      return nullptr;
   }
   return dict;
}

PyObject* buildSipSummary(const SipMessage& message)
{
   const std::string method = getMethodName(message.method()).c_str();
   const std::string requestUri = message.header(h_RequestLine).uri().toString().c_str();
   const std::string callId = message.header(h_CallId).value().c_str();
   const std::string callingNumber = message.header(h_From).uri().user().c_str();
   const std::string calledNumber = message.header(h_RequestLine).uri().user().c_str();

   std::string body;
   if (message.getContents() != nullptr)
   {
      const Data& bodyData = message.getContents()->getBodyData();
      body.assign(bodyData.data(), bodyData.size());
   }

   PyObject* dict = PyDict_New();
   if (dict == nullptr)
   {
      return nullptr;
   }
   const bool ok =
      addDictItem(dict, "method", PyUnicode_FromString(method.c_str())) &&
      addDictItem(dict, "request_uri", PyUnicode_FromString(requestUri.c_str())) &&
      addDictItem(dict, "call_id", PyUnicode_FromString(callId.c_str())) &&
      addDictItem(dict, "calling_number", PyUnicode_FromString(callingNumber.c_str())) &&
      addDictItem(dict, "called_number", PyUnicode_FromString(calledNumber.c_str())) &&
      addDictItem(dict, "body",
                  PyBytes_FromStringAndSize(body.data(), static_cast<Py_ssize_t>(body.size())));
   if (!ok)
   {
      Py_DECREF(dict);
      return nullptr;
   }
   return dict;
}

PyObject* buildRouteSetList(const SipMessage& message);

PyObject* buildEstablishedLegDict(const SipMessage& message,
                                  const std::string& peerContact,
                                  const std::string& localTagOverride = {})
{
   const std::string callId = message.header(h_CallId).value().c_str();
   std::string localTag = localTagOverride;
   if (localTag.empty() && message.header(h_To).exists(p_tag))
   {
      localTag = message.header(h_To).param(p_tag).c_str();
   }
   std::string remoteTag;
   if (message.header(h_From).exists(p_tag))
   {
      remoteTag = message.header(h_From).param(p_tag).c_str();
   }
   if (remoteTag.empty())
   {
      remoteTag = "peer-remote";
   }
   if (localTag.empty())
   {
      localTag = "as-runtime-local";
   }
   const std::string localUri = message.header(h_To).uri().toString().c_str();
   const std::string remoteUri = message.header(h_From).uri().toString().c_str();
   std::string remoteTarget = peerContact;
   if (remoteTarget.empty() && message.exists(h_Contacts))
   {
      remoteTarget = message.header(h_Contacts).front().uri().toString().c_str();
   }
   if (remoteTarget.empty())
   {
      remoteTarget = remoteUri;
   }
   const int localCseq = message.exists(h_CSeq) ? static_cast<int>(message.header(h_CSeq).sequence()) : 1;
   const int remoteCseq = 1;

   PyObject* routeList = buildRouteSetList(message);
   if (routeList == nullptr)
   {
      return nullptr;
   }
   PyObject* dict = PyDict_New();
   if (dict == nullptr)
   {
      Py_DECREF(routeList);
      return nullptr;
   }
   const bool ok =
      addDictItem(dict, "call_id", PyUnicode_FromString(callId.c_str())) &&
      addDictItem(dict, "local_tag", PyUnicode_FromString(localTag.c_str())) &&
      addDictItem(dict, "remote_tag", PyUnicode_FromString(remoteTag.c_str())) &&
      addDictItem(dict, "local_uri", PyUnicode_FromString(localUri.c_str())) &&
      addDictItem(dict, "remote_uri", PyUnicode_FromString(remoteUri.c_str())) &&
      addDictItem(dict, "remote_target", PyUnicode_FromString(remoteTarget.c_str())) &&
      addDictItem(dict, "route_set", routeList) &&
      addDictItem(dict, "local_cseq", PyLong_FromLong(localCseq)) &&
      addDictItem(dict, "remote_cseq", PyLong_FromLong(remoteCseq)) &&
      addDictItem(dict, "peer_contact", PyUnicode_FromString(remoteTarget.c_str()));
   if (!ok)
   {
      Py_DECREF(dict);
      return nullptr;
   }
   return dict;
}

PyObject* buildUacLegDict(const SipMessage& outboundInvite, const SipMessage& outboundAnswer)
{
   const std::string callId = outboundInvite.header(h_CallId).value().c_str();
   std::string localTag;
   if (outboundAnswer.header(h_From).exists(p_tag))
   {
      localTag = outboundAnswer.header(h_From).param(p_tag).c_str();
   }
   std::string remoteTag;
   if (outboundAnswer.header(h_To).exists(p_tag))
   {
      remoteTag = outboundAnswer.header(h_To).param(p_tag).c_str();
   }
   const std::string localUri = outboundInvite.header(h_From).uri().toString().c_str();
   const std::string remoteUri = outboundInvite.header(h_To).uri().toString().c_str();
   std::string remoteTarget = remoteUri;
   if (outboundAnswer.exists(h_Contacts))
   {
      remoteTarget = outboundAnswer.header(h_Contacts).front().uri().toString().c_str();
   }
   const int localCseq =
      outboundInvite.exists(h_CSeq) ? static_cast<int>(outboundInvite.header(h_CSeq).sequence()) : 1;
   const int remoteCseq = 1;

   // REQ-F-5 / RFC 3261 §12.1.2: the UAC route set derives from the downstream 2xx Record-Route, not from our own outbound INVITE.
   PyObject* routeList = buildRouteSetList(outboundAnswer);
   if (routeList == nullptr)
   {
      return nullptr;
   }
   PyObject* dict = PyDict_New();
   if (dict == nullptr)
   {
      Py_DECREF(routeList);
      return nullptr;
   }
   const bool ok =
      addDictItem(dict, "call_id", PyUnicode_FromString(callId.c_str())) &&
      addDictItem(dict, "local_tag", PyUnicode_FromString(localTag.c_str())) &&
      addDictItem(dict, "remote_tag", PyUnicode_FromString(remoteTag.c_str())) &&
      addDictItem(dict, "local_uri", PyUnicode_FromString(localUri.c_str())) &&
      addDictItem(dict, "remote_uri", PyUnicode_FromString(remoteUri.c_str())) &&
      addDictItem(dict, "remote_target", PyUnicode_FromString(remoteTarget.c_str())) &&
      addDictItem(dict, "route_set", routeList) &&
      addDictItem(dict, "local_cseq", PyLong_FromLong(localCseq)) &&
      addDictItem(dict, "remote_cseq", PyLong_FromLong(remoteCseq));
   if (!ok)
   {
      Py_DECREF(dict);
      return nullptr;
   }
   return dict;
}

void callPythonDialogCallback(PyObject* callback, PyObject* argument)
{
   if (callback == nullptr || argument == nullptr)
   {
      Py_XDECREF(argument);
      return;
   }
   PyGILState_STATE gilState = PyGILState_Ensure();
   PyObject* result = PyObject_CallFunctionObjArgs(callback, argument, nullptr);
   Py_XDECREF(argument);
   if (result == nullptr)
   {
      const std::string error = takePythonError();
      std::cerr << "RESIP_RUNTIME_DIALOG_CALLBACK_ERROR message=" << error << std::endl;
      PyErr_Clear();
   }
   else
   {
      Py_DECREF(result);
   }
   PyGILState_Release(gilState);
}

// See ADR-0031: the raw wire text for an event is produced by the stack's own
// encoder (SipMessage::encode into a rutil::DataStream — SipMessage.hxx L489,
// rutil/DataStream.hxx) — no serializer is invented at the bridge boundary
// (AGENT.md §5 honesty seam). Empty string means "raw not obtainable".
std::string encodeSipRaw(const SipMessage& message)
{
   Data encoded;
   try
   {
      DataStream stream(encoded);
      message.encode(stream);
   }
   catch (...)
   {
      return {};
   }
   return std::string(encoded.data(), encoded.size());
}

// See ADR-0031 (leg-terminated fact event, D8 closed by E19): the DUM
// TerminatedReason rides the event as a short snake_case token — the REQ-F-8
// field table is "at least", and the reason is the honest description of how
// the leg's dialog usage ended.
const char* terminatedReasonToken(InviteSessionHandler::TerminatedReason reason)
{
   switch (reason)
   {
      case InviteSessionHandler::Error: return "error";
      case InviteSessionHandler::Timeout: return "timeout";
      case InviteSessionHandler::Replaced: return "replaced";
      case InviteSessionHandler::LocalBye: return "local_bye";
      case InviteSessionHandler::RemoteBye: return "remote_bye";
      case InviteSessionHandler::LocalCancel: return "local_cancel";
      case InviteSessionHandler::RemoteCancel: return "remote_cancel";
      case InviteSessionHandler::Rejected: return "rejected";
      case InviteSessionHandler::Referred: return "referred";
      default: return "unknown";
   }
}

// See ADR-0031: one structured event dict per product-relevant occurrence,
// delivered through the Python event callback. Fields: event, direction
// ("in"/"out"), method, status (responses), call_id (the leg the message
// belongs to), inbound_call_id/outbound_call_id (both when the cross-leg
// mapping is known), raw (when obtainable), reason (leg-terminated only).
// Non-blocking discipline: one dict build + one call, no I/O; a raising
// consumer is contained here and reported on stderr as a bridge-lifecycle
// line (call events themselves never go to stdout/stderr).
void emitCallEvent(ListenerState* state,
                   const char* eventName,
                   const char* direction,
                   const char* method,
                   int status,
                   const std::string& callId,
                   const std::string& inboundCallId,
                   const std::string& outboundCallId,
                   const std::string& raw,
                   const std::string& reason = {})
{
   if (state == nullptr || state->eventCallback == nullptr)
   {
      return;
   }
   PyGILState_STATE gilState = PyGILState_Ensure();
   PyObject* dict = PyDict_New();
   if (dict == nullptr)
   {
      PyErr_Clear();
      PyGILState_Release(gilState);
      return;
   }
   PyObject* statusValue = nullptr;
   if (status >= 100)
   {
      statusValue = PyLong_FromLong(status);
   }
   else
   {
      Py_INCREF(Py_None);
      statusValue = Py_None;
   }
   const bool ok = addDictItem(dict, "event", PyUnicode_FromString(eventName)) &&
                   addDictItem(dict, "direction", PyUnicode_FromString(direction)) &&
                   addDictItem(dict, "method", PyUnicode_FromString(method)) &&
                   addDictItem(dict, "status", statusValue) &&
                   addDictItem(dict, "call_id", PyUnicode_FromString(callId.c_str()));
   if (!inboundCallId.empty())
   {
      addDictItem(dict, "inbound_call_id", PyUnicode_FromString(inboundCallId.c_str()));
   }
   if (!outboundCallId.empty())
   {
      addDictItem(dict, "outbound_call_id", PyUnicode_FromString(outboundCallId.c_str()));
   }
   if (!raw.empty())
   {
      addDictItem(dict, "raw", PyUnicode_FromStringAndSize(raw.data(), static_cast<Py_ssize_t>(raw.size())));
   }
   if (!reason.empty())
   {
      addDictItem(dict, "reason", PyUnicode_FromString(reason.c_str()));
   }
   if (!ok)
   {
      PyErr_Clear();
      Py_DECREF(dict);
      PyGILState_Release(gilState);
      return;
   }
   PyObject* result = PyObject_CallFunctionObjArgs(state->eventCallback, dict, nullptr);
   Py_DECREF(dict);
   if (result == nullptr)
   {
      const std::string error = takePythonError();
      std::cerr << "RESIP_RUNTIME_DIALOG_CALLBACK_ERROR message=" << error << std::endl;
      PyErr_Clear();
   }
   else
   {
      Py_DECREF(result);
   }
   PyGILState_Release(gilState);
}

InviteCallbackResult callPythonOnInvite(ListenerState* state, const SipMessage& message)
{
   InviteCallbackResult callbackResult;
   PyGILState_STATE gilState = PyGILState_Ensure();

   PyObject* peerDict = buildPeerDict(message.getSource(), state);
   PyObject* sipSummary = buildSipSummary(message);
   PyObject* result = nullptr;
   if (peerDict != nullptr && sipSummary != nullptr)
   {
      result = PyObject_CallFunctionObjArgs(
         state->callback, peerDict, sipSummary, nullptr);
   }

   Py_XDECREF(peerDict);
   Py_XDECREF(sipSummary);

   const bool hasResult = result != nullptr;
   long statusCode = 500;
   if (hasResult)
   {
      if (PyLong_Check(result))
      {
         statusCode = PyLong_AsLong(result);
      }
      else if (PyDict_Check(result))
      {
         PyObject* statusObject = PyDict_GetItemString(result, "status");
         PyObject* routeObject = PyDict_GetItemString(result, "route_target");
         if (statusObject != nullptr)
         {
            statusCode = PyLong_AsLong(statusObject);
         }
         if (routeObject != nullptr && PyUnicode_Check(routeObject))
         {
            const char* routeUtf8 = PyUnicode_AsUTF8(routeObject);
            if (routeUtf8 != nullptr)
            {
               callbackResult.routeTarget = routeUtf8;
               callbackResult.forwardOutbound = !callbackResult.routeTarget.empty();
            }
         }
      }
      Py_DECREF(result);
   }

   if (PyErr_Occurred() != nullptr || !hasResult)
   {
      const std::string error = takePythonError();
      std::cerr << "RESIP_RUNTIME_CALLBACK_ERROR message=" << error << std::endl;
      statusCode = 500;
   }
   else if (statusCode < 100 || statusCode > 699)
   {
      const bool acceptContinue =
         state != nullptr && state->transportConfig.acceptAllInvites && statusCode == 0;
      const bool forwardContinue = statusCode == 0 && callbackResult.forwardOutbound;
      if (!acceptContinue && !forwardContinue)
      {
         std::cerr << "RESIP_RUNTIME_CALLBACK_ERROR invalid_status=" << statusCode << std::endl;
         statusCode = 500;
      }
   }

   callbackResult.statusCode = static_cast<int>(statusCode);
   PyGILState_Release(gilState);
   return callbackResult;
}

SdpContents minimalHarnessAnswer(const std::string& advertisedAddress)
{
   // SdpContents(HeaderFieldValue) stores the buffer with NoOwnership. A
   // temporary string would be destroyed on return and DUM would encode a
   // dangling body (400, ParseBuffer expected 'v'). Session fields are owned.
   SdpContents answer;
   const Data address(advertisedAddress.c_str());
   SdpContents::Session::Origin origin(Data("as-runtime"), 0, 0, SdpContents::IP4, address);
   SdpContents::Session session(0, origin, Data("as-runtime-harness"));
   session.connection() = SdpContents::Session::Connection(SdpContents::IP4, address);
   session.addTime(SdpContents::Session::Time(0, 0));

   SdpContents::Session::Medium medium(Data("audio"), 9, 0, Data("RTP/AVP"));
   medium.addFormat("0");
   medium.addAttribute("rtpmap", "0 PCMU/8000");
   session.addMedium(medium);
   answer.session() = session;
   return answer;
}

PyObject* buildRouteSetList(const SipMessage& message)
{
   PyObject* routeList = PyList_New(0);
   if (routeList == nullptr)
   {
      return nullptr;
   }
   if (!message.exists(h_RecordRoutes))
   {
      return routeList;
   }
   const auto& routes = message.header(h_RecordRoutes);
   for (auto route = routes.begin(); route != routes.end(); ++route)
   {
      const std::string value = route->uri().toString().c_str();
      PyObject* item = PyUnicode_FromString(value.c_str());
      if (item == nullptr || PyList_Append(routeList, item) != 0)
      {
         Py_XDECREF(item);
         Py_DECREF(routeList);
         return nullptr;
      }
      Py_DECREF(item);
   }
   return routeList;
}

class MinimalAppDialogSet : public AppDialogSet
{
public:
   explicit MinimalAppDialogSet(DialogUsageManager& dum) : AppDialogSet(dum) {}

   AppDialog* createAppDialog(const SipMessage&) override
   {
      return new AppDialog(mDum);
   }

   std::shared_ptr<UserProfile> selectUASUserProfile(const SipMessage&) override
   {
      return mDum.getMasterUserProfile();
   }
};

class MinimalAppDialogSetFactory : public AppDialogSetFactory
{
public:
   AppDialogSet* createAppDialogSet(DialogUsageManager& dum,
                                    const SipMessage&) override
   {
      return new MinimalAppDialogSet(dum);
   }
};

// See ADR-0031: the wire-boundary event seam. Transport::SipMessageLoggingHandler
// fires for every datagram at the actual send/receive boundary
// (TransportSelector.cxx L1343 for outbound after decoration, Transport.cxx
// pushRxMsgUp for inbound), so every wire message on both legs — including
// stack-generated 100/ACK and the relayed responses — surfaces exactly once
// with its raw text. This is what makes REQ-F-8 criterion 1 (full wire event
// coverage) and F-3 (outbound trace capture) real. The initial inbound INVITE
// is skipped: the on_invite callback already captures it into the trace, and a
// second record would double-count it.
class WireCaptureHandler : public Transport::SipMessageLoggingHandler
{
public:
   explicit WireCaptureHandler(ListenerState* state) : mState(state) {}

   void outboundMessage(const Tuple& source, const Tuple& destination,
                        const SipMessage& message) override
   {
      if (mState == nullptr)
      {
         return;
      }
      const std::string callId = message.header(h_CallId).value().c_str();
      if (message.isRequest() && message.header(h_RequestLine).method() == INVITE)
      {
         // See ADR-0030: capture the transmitted INVITE (stack-assigned Via
         // branch included) for the Calling-state CANCEL raw send.
         ListenerState::WireInviteCapture capture;
         capture.invite = std::shared_ptr<SipMessage>(dynamic_cast<SipMessage*>(message.clone()));
         capture.destination = destination;
         capture.transport = source.getType();
         if (capture.invite)
         {
            std::lock_guard<std::mutex> lock(mState->wireMutex);
            mState->wireInvitesByCallId[callId] = std::move(capture);
            static constexpr std::size_t kMaxWireCaptures = 2048;
            while (mState->wireInvitesByCallId.size() > kMaxWireCaptures)
            {
               mState->wireInvitesByCallId.erase(mState->wireInvitesByCallId.begin());
            }
         }
      }
      const char* method = message.isRequest()
         ? getMethodName(message.header(h_RequestLine).method()).c_str()
         : getMethodName(message.header(h_CSeq).method()).c_str();
      const int status =
         message.isResponse() ? message.header(h_StatusLine).statusCode() : 0;
      std::string inboundId;
      std::string outboundId;
      resolveLegIds(callId, inboundId, outboundId);
      emitCallEvent(mState, "RESIP_RUNTIME_WIRE_OUT", "out", method, status, callId,
                    inboundId, outboundId, encodeSipRaw(message));
   }

   void inboundMessage(const Tuple& source, const Tuple& destination,
                       const SipMessage& message) override
   {
      if (mState == nullptr)
      {
         return;
      }
      const std::string callId = message.header(h_CallId).value().c_str();
      if (message.isRequest() && message.header(h_RequestLine).method() == INVITE &&
          message.header(h_CSeq).sequence() == 1)
      {
         // Initial-call INVITE: owned by the on_invite decision path (no
         // second event, no double trace).
         return;
      }
      const char* method = message.isRequest()
         ? getMethodName(message.header(h_RequestLine).method()).c_str()
         : getMethodName(message.header(h_CSeq).method()).c_str();
      const int status =
         message.isResponse() ? message.header(h_StatusLine).statusCode() : 0;
      std::string inboundId;
      std::string outboundId;
      resolveLegIds(callId, inboundId, outboundId);
      emitCallEvent(mState, "RESIP_RUNTIME_WIRE_IN", "in", method, status, callId,
                    inboundId, outboundId, encodeSipRaw(message));
   }

private:
   void resolveLegIds(const std::string& callId, std::string& inboundId,
                      std::string& outboundId) const
   {
      if (mState == nullptr)
      {
         return;
      }
      std::lock_guard<std::mutex> lock(mState->correlationMutex);
      const auto asOutbound = mState->inboundForOutboundCallId.find(callId);
      if (asOutbound != mState->inboundForOutboundCallId.end())
      {
         outboundId = callId;
         inboundId = asOutbound->second;
         return;
      }
      const auto asInbound = mState->outboundForInboundCallId.find(callId);
      if (asInbound != mState->outboundForInboundCallId.end())
      {
         inboundId = callId;
         outboundId = asInbound->second;
      }
   }

   ListenerState* mState;
};

class MinimalInviteSessionHandler : public InviteSessionHandler
{
public:
   explicit MinimalInviteSessionHandler(ListenerState* state)
      : InviteSessionHandler(false), mState(state)
   {
   }

   void setDum(DialogUsageManager& dum)
   {
      mDum = &dum;
   }

   void notifyDialogEstablished(const std::string& localTag)
   {
      if (mState == nullptr || mState->establishedCallback == nullptr || mNotifiedEstablished ||
          mInviteMessage == nullptr)
      {
         return;
      }
      try
      {
         mNotifiedEstablished = true;
         mEstablishedCallId = mInviteMessage->header(h_CallId).value().c_str();
         PyGILState_STATE gilState = PyGILState_Ensure();
         PyObject* legDict = buildEstablishedLegDict(*mInviteMessage, mPeerContact, localTag);
         if (legDict != nullptr && mOutboundInviteMessage != nullptr && mOutboundAnswerMessage != nullptr)
         {
            PyObject* uacDict =
               buildUacLegDict(*mOutboundInviteMessage, *mOutboundAnswerMessage);
            if (uacDict != nullptr)
            {
               PyDict_SetItemString(legDict, "uac_leg", uacDict);
               Py_DECREF(uacDict);
            }
         }
         PyObject* callback = mState->establishedCallback;
         PyObject* result = nullptr;
         if (legDict != nullptr && callback != nullptr)
         {
            result = PyObject_CallFunctionObjArgs(callback, legDict, nullptr);
         }
         Py_XDECREF(legDict);
         if (result == nullptr)
         {
            const std::string error = takePythonError();
            std::cerr << "RESIP_RUNTIME_DIALOG_CALLBACK_ERROR message=" << error << std::endl;
            PyErr_Clear();
         }
         else
         {
            Py_DECREF(result);
         }
         PyGILState_Release(gilState);
      }
      catch (const std::exception& error)
      {
         std::cerr << "RESIP_RUNTIME_DIALOG_NOTIFY_ERROR message=" << error.what() << std::endl;
         mNotifiedEstablished = false;
      }
   }

   void acceptHarnessSession(ServerInviteSessionHandle serverSession,
                             InviteSessionHandle session)
   {
      const std::string advertised =
         mState != nullptr ? mState->transportConfig.advertisedAddress : "127.0.0.1";
      SdpContents answer = minimalHarnessAnswer(advertised);
      session->provideAnswer(answer);
      if (serverSession.isValid())
      {
         serverSession->accept(200);
         mPendingEstablishedNotify = true;
      }
   }

   void consumePendingEstablishedNotify()
   {
      if (!mPendingEstablishedNotify)
      {
         return;
      }
      mPendingEstablishedNotify = false;
      notifyDialogEstablished(mHarnessLocalTag);
   }

   // See ADR-0029 decision 8 (E19): called from the runtime main loop (50 ms
   // cadence — plenty for a 16 s deadline). Fires the mapped final response
   // for in-term session modifications whose out-term answer never arrived,
   // before the upstream UAC's Timer F timeout case can tear the dialog.
   // Snapshot-then-act: reject() hands the message to the stack without
   // re-entering DUM dispatch synchronously, but a leg death racing the scan
   // (BYE/CANCEL mid-modification) may erase records — iterating over copied
   // shared_ptrs keeps the scan safe either way.
   void checkInTermRelayAnswerDeadline()
   {
      const auto now = std::chrono::steady_clock::now();
      std::vector<std::shared_ptr<ForwardedCall>> expired;
      for (const auto& entry : mCallsByInboundCallId)
      {
         if (entry.second->inTermAnswerPending &&
             now - entry.second->inTermAnswerPendingSince >= kInTermRelayAnswerDeadline)
         {
            expired.push_back(entry.second);
         }
      }
      for (const auto& record : expired)
      {
         const std::string method = record->inTermAnswerPendingMethod;
         const std::string inboundCallId = record->inboundCallId;
         const std::string outboundCallId = record->outboundCallId;
         record->inTermAnswerPending = false;
         // Semantic event only — the wire-boundary handler carries the raw
         // 500 text (ADR-0031).
         emitCallEvent(mState, "RESIP_RUNTIME_IN_DIALOG_RELAY_TIMEOUT", "out",
                       method.c_str(), 500, inboundCallId, inboundCallId,
                       outboundCallId, {}, "answer_deadline_exceeded");
         if (record->inboundSession.isValid())
         {
            try
            {
               record->inboundSession->reject(500);
            }
            catch (const std::exception&)
            {
            }
         }
      }
   }

   void onNewSession(ServerInviteSessionHandle session,
                     InviteSession::OfferAnswerType,
                     const SipMessage& message) override
   {
      const InviteCallbackResult callback = callPythonOnInvite(mState, message);
      const int statusCode = callback.statusCode;
      if (mState->transportConfig.acceptAllInvites && statusCode == 0)
      {
         mServerSession = session;
         if (message.exists(h_Contacts))
         {
            mPeerContact = message.header(h_Contacts).front().uri().toString().c_str();
         }
         else
         {
            mPeerContact = message.header(h_From).uri().toString().c_str();
         }
         mInviteMessage = std::make_unique<SipMessage>(message);
         mHarnessLocalTag = "as-runtime-local";
         session->provisional(100);
         session->provisional(180);
         return;
      }
      if (statusCode == 0 && callback.forwardOutbound && mDum != nullptr)
      {
         try
         {
            mServerSession = session;
            mInviteMessage = std::make_unique<SipMessage>(message);
            if (message.exists(h_Contacts))
            {
               mPeerContact = message.header(h_Contacts).front().uri().toString().c_str();
            }
            else
            {
               mPeerContact = message.header(h_From).uri().toString().c_str();
            }
            session->provisional(100);
            Data routeData(callback.routeTarget.c_str());
            NameAddr target{Uri(routeData)};
            const Contents* inboundOffer = message.getContents();
            std::shared_ptr<SipMessage> outbound = mDum->makeInviteSession(
               target, mDum->getMasterUserProfile(), inboundOffer);
            if (!outbound)
            {
               throw std::runtime_error("DUM did not create an outbound INVITE");
            }
            const std::string incomingCallId = message.header(h_CallId).value().c_str();
            const std::string outgoingCallId = outbound->header(h_CallId).value().c_str();
            if (outgoingCallId.empty() || outgoingCallId == incomingCallId)
            {
               throw std::runtime_error("DUM did not generate a distinct outbound Call-ID");
            }
            // See ADR-0029/ADR-0030: the cross-leg mapping is recorded at
            // INVITE-SENT time, keyed per Call-ID pair — not derived from
            // response-driven callbacks (the probe-d branch-② shape never sees
            // a downstream response, so onNewSession(client) never fired).
            auto record = std::make_shared<ForwardedCall>();
            record->inboundCallId = incomingCallId;
            record->outboundCallId = outgoingCallId;
            record->outboundDialogSetId = std::make_unique<DialogSetId>(*outbound);
            record->outboundInvite = std::make_shared<SipMessage>(*outbound);
            record->inboundSession = session;
            registerForwardedCall(record);
            mOutboundInviteMessage = std::make_unique<SipMessage>(*outbound);
            mDum->send(outbound);
            // Semantic event only — the wire-boundary handler carries the raw
            // INVITE text (ADR-0031), keyed to the outbound leg Call-ID.
            emitCallEvent(mState, "RESIP_RUNTIME_UAC_INVITE_SENT", "out", "INVITE", 0,
                          outgoingCallId, incomingCallId, outgoingCallId, {});
            return;
         }
         catch (const std::exception& error)
         {
            emitCallEvent(mState, "RESIP_RUNTIME_FORWARD_ERROR", "in", "INVITE", 0,
                          message.header(h_CallId).value().c_str(), {}, {}, {});
            session->reject(500);
            return;
         }
      }
      if (statusCode == 0)
      {
         session->reject(500);
         return;
      }
      session->reject(statusCode);
   }

   void onNewSession(ClientInviteSessionHandle clientSession,
                     InviteSession::OfferAnswerType,
                     const SipMessage& message) override
   {
      auto record = findForwardedCallByAnyId(message.header(h_CallId).value().c_str());
      if (!record)
      {
         return;
      }
      // See ADR-0029: per-call record holds the outbound session handle for the
      // life of the call; the cross-leg mapping itself was registered at
      // INVITE-SENT time (onNewSession(server) forward branch).
      record->outboundSession = clientSession;
   }

   void onFailure(ClientInviteSessionHandle, const SipMessage& message) override
   {
      const std::string outgoingCallId = message.header(h_CallId).value().c_str();
      auto record = findForwardedCallByAnyId(outgoingCallId);
      if (!record)
      {
         return;
      }
      const int downstreamStatus = message.header(h_StatusLine).statusCode();
      // See ADR-0030: the outbound INVITE transaction is dead from here on —
      // the CANCEL-forward liveness check keys off this flag.
      record->outboundInviteFinalSeen = true;
      // Semantic event only — the wire event carries the raw 487/failure text.
      emitCallEvent(mState, "RESIP_RUNTIME_UAC_FAILURE", "in",
                    message.header(h_CSeq).method() == UPDATE ? "UPDATE" : "INVITE",
                    downstreamStatus, outgoingCallId, record->inboundCallId,
                    record->outboundCallId, {});
      if (record->terminalCorrelationDone)
      {
         return;
      }
      // See ADR-0030 (exactly-once late-487 mapping): one terminal correlation
      // outcome per call — the mapped rejection when the inbound leg is still
      // alive, otherwise a single terminal-correlation event (the probe-d
      // double `UAC_FAILURE` came from reject() on a handle whose session the
      // inbound CANCEL had already destroyed, re-entered via DUM's dispatch
      // catch block). The record is dropped either way, so a re-dispatch can
      // not produce a second outcome.
      record->terminalCorrelationDone = true;
      const int upstreamStatus = mapUpstreamFailureStatus(downstreamStatus);
      if (record->inboundSession.isValid())
      {
         try
         {
            record->inboundSession->reject(upstreamStatus);
            emitCallEvent(mState, "RESIP_RUNTIME_UAS_FAILURE_MAPPED", "out",
                          "INVITE", upstreamStatus, record->inboundCallId,
                          record->inboundCallId, record->outboundCallId, {});
         }
         catch (const std::exception&)
         {
            emitCallEvent(mState, "RESIP_RUNTIME_UAS_TERMINAL_CORRELATION", "in",
                          "INVITE", downstreamStatus, record->inboundCallId,
                          record->inboundCallId, record->outboundCallId, {});
         }
      }
      else
      {
         emitCallEvent(mState, "RESIP_RUNTIME_UAS_TERMINAL_CORRELATION", "in",
                       "INVITE", downstreamStatus, record->inboundCallId,
                       record->inboundCallId, record->outboundCallId, {});
      }
      eraseForwardedCall(*record);
   }
   void onEarlyMedia(ClientInviteSessionHandle, const SipMessage&,
                     const SdpContents&) override
   {
   }
   void onProvisional(ClientInviteSessionHandle, const SipMessage& message) override
   {
      if (mState == nullptr) return;
      const std::string callId = message.header(h_CallId).value().c_str();
      auto record = findForwardedCallByAnyId(callId);
      if (!record || !record->inboundSession.isValid() || record->established) return;
      try
      {
         int status = message.header(h_StatusLine).statusCode();
         record->inboundSession->provisional(status);
         emitCallEvent(mState, "RESIP_RUNTIME_IN_DIALOG_PROVISIONAL_RELAYED", "out",
                       "INVITE", status, record->outboundCallId,
                       record->inboundCallId, record->outboundCallId, {});
      }
      catch (const std::exception&)
      {
         // swallow — best effort relay
      }
   }
   void onConnected(ClientInviteSessionHandle, const SipMessage&) override {}
   void onConnected(InviteSessionHandle, const SipMessage&) override {}
   void onTerminated(InviteSessionHandle session, TerminatedReason reason,
                    const SipMessage* message) override
   {
      // See ADR-0031 / REQ-F-8 (the leg-terminated fact event; D8, closed by
      // E19): one event per terminating leg, emitted before the semantic
      // handlers below resolve or erase the per-call record. This event is the
      // fact that a leg's dialog usage ended; the semantic events below (BYE
      // forward, CANCEL forward, terminal correlation) keep describing what
      // the bridge did about it, so the two surfaces do not double-record each
      // other. The Python side turns this event into the call-end trace mark
      // (notify_leg_terminated — closes E13 F-2) and the controller drop.
      std::string terminatedCallId;
      if (message != nullptr)
      {
         terminatedCallId = message->header(h_CallId).value().c_str();
      }
      else if (session.isValid())
      {
         terminatedCallId = session->getCallId().c_str();
      }
      if (!terminatedCallId.empty())
      {
         std::string inboundCallId;
         std::string outboundCallId;
         bool inTermLeg = true;
         if (const auto record = findForwardedCallByAnyId(terminatedCallId))
         {
            inTermLeg = (terminatedCallId == record->inboundCallId);
            inboundCallId = record->inboundCallId;
            outboundCallId = record->outboundCallId;
         }
         else if (
            session.isValid()
            && dynamic_cast<ServerInviteSession*>(session.get()) == nullptr)
         {
            // Record already reaped (the peer leg's semantic handler erased it
            // first): the DUM session class still tells the legs apart — a
            // client-side session is the out-term leg.
            inTermLeg = false;
         }
         emitCallEvent(mState, "RESIP_RUNTIME_LEG_TERMINATED",
                       inTermLeg ? "in" : "out", "INVITE", 0, terminatedCallId,
                       inboundCallId, outboundCallId, {},
                       terminatedReasonToken(reason));
      }

      // E18-①: unconditional outbound leg teardown when mapping exists
      if (const auto record = findForwardedCallByAnyId(terminatedCallId))
      {
         if (record->outboundDialogSetId && mDum != nullptr)
         {
            try
            {
               mDum->end(*record->outboundDialogSetId);
            }
            catch (const std::exception&)
            {
               // swallow — best effort teardown; mapping will still be erased
            }
            eraseForwardedCall(*record);  // reclaim both maps + correlation registry
         }
      }

      if (reason == RemoteBye && message != nullptr)
      {
         const std::string inboundCallId = message->header(h_CallId).value().c_str();
         auto record = findForwardedCallByAnyId(inboundCallId);
         if (record && record->outboundDialogSetId && mDum != nullptr)
         {
            const std::string outgoingCallId = record->outboundCallId;
            // Semantic event only — the wire event carries the raw BYE text
            // (ADR-0031: transport-boundary handler owns raw-text capture, so
            // the trace records each message exactly once).
            emitCallEvent(mState, "RESIP_RUNTIME_REQUEST_RECEIVED", "in", "BYE",
                          0, inboundCallId, inboundCallId, outgoingCallId, {});
            try
            {
               mDum->end(*record->outboundDialogSetId);
               emitCallEvent(mState, "RESIP_RUNTIME_OUTBOUND_BYE_FORWARD", "out",
                             "BYE", 0, outgoingCallId, inboundCallId,
                             outgoingCallId, {});
            }
            catch (const std::exception&)
            {
               emitCallEvent(mState, "RESIP_RUNTIME_OUTBOUND_BYE_ERROR", "in",
                             "BYE", 0, outgoingCallId, inboundCallId,
                             outgoingCallId, {});
            }
            eraseForwardedCall(*record);
         }
         else
         {
            emitCallEvent(mState, "RESIP_RUNTIME_REQUEST_RECEIVED", "in", "BYE",
                          0, inboundCallId, {}, {}, {});
         }
      }

      // See ADR-0030: the CANCEL forward is driven by the CANCEL event plus
      // mapping liveness — outbound INVITE transaction still alive (no final
      // response processed downstream) and the inbound↔outbound mapping
      // exists — regardless of what the downstream leg has produced, including
      // nothing. DUM exposes no onCancel virtual (source-verified in lld §5.1);
      // onTerminated(RemoteCancel, cancel-message) is DUM's only observable
      // CANCEL surface, so the forward is gated on per-call liveness state, not
      // on the shared mForwardActive flag the probe-d shape defeated.
      if (reason == RemoteCancel && message != nullptr && mDum != nullptr)
      {
         const std::string inboundCallId = message->header(h_CallId).value().c_str();
         auto record = findForwardedCallByAnyId(inboundCallId);
         if (record && !record->outboundInviteFinalSeen && !record->cancelForwarded &&
             record->outboundInvite != nullptr)
         {
            emitCallEvent(mState, "RESIP_RUNTIME_CANCEL_RECEIVED", "in", "CANCEL",
                          0, inboundCallId, inboundCallId,
                          record->outboundCallId, {});
            record->cancelForwarded = true;
            try
            {
               forwardCancelDownstream(*record);
               emitCallEvent(mState, "RESIP_RUNTIME_OUTBOUND_CANCEL_FORWARD", "out",
                             "CANCEL", 0, record->outboundCallId, inboundCallId,
                             record->outboundCallId, {});
            }
            catch (const std::exception&)
            {
               emitCallEvent(mState, "RESIP_RUNTIME_OUTBOUND_CANCEL_ERROR", "in",
                             "CANCEL", 0, record->outboundCallId, inboundCallId,
                             record->outboundCallId, {});
            }
         }
      }

      if (mState == nullptr || mState->terminatedCallback == nullptr || mEstablishedCallId.empty())
      {
         return;
      }
      std::string callId = mEstablishedCallId;
      if (message != nullptr)
      {
         callId = message->header(h_CallId).value().c_str();
      }
      else if (session.isValid())
      {
         callId = session->getCallId().c_str();
      }
      PyObject* callIdObject = PyUnicode_FromString(callId.c_str());
      callPythonDialogCallback(mState->terminatedCallback, callIdObject);
      mEstablishedCallId.clear();
      mNotifiedEstablished = false;
   }
   void onForkDestroyed(ClientInviteSessionHandle) override {}
   void onRedirected(ClientInviteSessionHandle, const SipMessage&) override {}
   void onAnswer(InviteSessionHandle session, const SipMessage& message,
                 const SdpContents& answer) override
   {
      auto record = findForwardedCallByAnyId(message.header(h_CallId).value().c_str());
      if (!record)
      {
         return;
      }
      const std::string answerCallId = message.header(h_CallId).value().c_str();
      if (!record->established)
      {
         // Initial-call answer relay: the downstream 200 (with SDP answer) is
         // relayed upstream (existing REQ-F-2 behavior; regression baseline).
         if (message.header(h_StatusLine).statusCode() != 200)
         {
            return;
         }
         try
         {
            record->inboundSession->provideAnswer(answer);
            record->inboundSession->accept(200);
            mHarnessLocalTag = record->inboundSession->getDialogId().getLocalTag().c_str();
            mOutboundAnswerMessage = std::make_unique<SipMessage>(message);
            record->established = true;
            record->outboundInviteFinalSeen = true;
            mPendingEstablishedNotify = true;
            emitCallEvent(mState, "RESIP_RUNTIME_UAS_ANSWER_RELAYED", "out", "INVITE",
                          200, record->inboundCallId, record->inboundCallId,
                          record->outboundCallId, encodeSipRaw(message));
         }
         catch (const std::exception&)
         {
            emitCallEvent(mState, "RESIP_RUNTIME_ANSWER_RELAY_ERROR", "in", "INVITE",
                          message.header(h_StatusLine).statusCode(),
                          record->inboundCallId, record->inboundCallId,
                          record->outboundCallId, {});
         }
         return;
      }

      // See ADR-0029 (F-9): after establishment, an answer that arrives on one
      // leg belongs to the in-dialog session modification relayed to the peer —
      // relay it back via provideAnswer. DUM addresses the answer to the
      // request that is outstanding on that leg (re-INVITE 200, UPDATE 200, or
      // the ACK of a 200-carrying-offer), so the receiving leg's 200 keeps the
      // method of the request it originally received.
      const bool fromInbound = answerCallId == record->inboundCallId;
      emitCallEvent(mState, "RESIP_RUNTIME_IN_DIALOG_ANSWER_RECEIVED", "in",
                    message.header(h_CSeq).method() == UPDATE ? "UPDATE" : "INVITE",
                    message.header(h_StatusLine).statusCode(), answerCallId,
                    record->inboundCallId, record->outboundCallId, {});
      try
      {
         if (fromInbound)
         {
            if (record->outboundSession.isValid())
            {
               record->outboundSession->provideAnswer(answer);
               emitCallEvent(mState, "RESIP_RUNTIME_IN_DIALOG_ANSWER_RELAYED", "out",
                             "INVITE", 0, record->outboundCallId,
                             record->inboundCallId, record->outboundCallId, {});
            }
         }
         else if (record->inboundSession.isValid() && record->inTermAnswerPending)
         {
            // See ADR-0029 decisions 7/8 (E19): the out-term answer closes the
            // in-term wait — the in-term final response goes out here, so the
            // answer deadline is disarmed only after the vendor accepts it (a
            // throw leaves the deadline armed as the backstop). A late answer
            // after the deadline already fired finds no pending request (the
            // mapped 500 went out; session parameters stay unchanged, RFC 3311
            // §5.3) and is not mis-relayed into a Connected session.
            record->inboundSession->provideAnswer(answer);
            record->inTermAnswerPending = false;
            emitCallEvent(mState, "RESIP_RUNTIME_IN_DIALOG_ANSWER_RELAYED", "out",
                          "INVITE", 0, record->inboundCallId,
                          record->inboundCallId, record->outboundCallId, {});
         }
      }
      catch (const std::exception&)
      {
         emitCallEvent(mState, "RESIP_RUNTIME_ANSWER_RELAY_ERROR", "in", "INVITE",
                       message.header(h_StatusLine).statusCode(), answerCallId,
                       record->inboundCallId, record->outboundCallId, {});
      }
      (void)session;
   }
   void onOffer(InviteSessionHandle session, const SipMessage& message,
                const SdpContents& sdp) override
   {
      // See ADR-0029 (F-9): an in-dialog offer (re-INVITE or UPDATE with SDP)
      // received on an established forwarded call is relayed to the peer leg
      // with the offer body; the peer's answer is relayed back through
      // onAnswer. The relay lives at the DUM session layer — provideOffer on
      // the peer's InviteSession handle — with per-call correlation (this
      // replaces the observed onOffer no-op that left re-INVITE/UPDATE
      // transactions hanging after the stack's automatic 100 Trying).
      auto record = findForwardedCallByAnyId(message.header(h_CallId).value().c_str());
      if (record && record->established)
      {
         const std::string requestCallId = message.header(h_CallId).value().c_str();
         const char* method =
            message.header(h_CSeq).method() == UPDATE ? "UPDATE" : "INVITE";
         // Bodyless-UPDATE relay echo (see onReadyToSend): the 200-offer my own
         // requestOffer() solicited is answered session-locally with the
         // current SDP — it completes the forwarded refresh, it is not a new
         // cross-leg offer.
         if (record->localAnswerPendingOnOutbound && requestCallId == record->outboundCallId)
         {
            record->localAnswerPendingOnOutbound = false;
            try
            {
               session->provideAnswer(session->getLocalSdp());
            }
            catch (const std::exception&)
            {
            }
            return;
         }
         if (record->localAnswerPendingOnInbound && requestCallId == record->inboundCallId)
         {
            record->localAnswerPendingOnInbound = false;
            try
            {
               session->provideAnswer(session->getLocalSdp());
            }
            catch (const std::exception&)
            {
            }
            return;
         }
         emitCallEvent(mState, "RESIP_RUNTIME_IN_DIALOG_REQUEST_RECEIVED", "in",
                       method, 0, requestCallId, record->inboundCallId,
                       record->outboundCallId, {});
         const bool fromInbound = requestCallId == record->inboundCallId;
         try
         {
            if (fromInbound)
            {
               if (!record->outboundSession.isValid())
               {
                  throw std::runtime_error("outbound session handle invalid");
               }
               record->outboundSession->provideOffer(sdp);
            }
            else
            {
               if (!record->inboundSession.isValid())
               {
                  throw std::runtime_error("inbound session handle invalid");
               }
               record->inboundSession->provideOffer(sdp);
            }
            emitCallEvent(mState, "RESIP_RUNTIME_IN_DIALOG_REQUEST_FORWARDED", "out",
                          method, 0, fromInbound ? record->outboundCallId : record->inboundCallId,
                          record->inboundCallId, record->outboundCallId, {});
            // See ADR-0029 decisions 7/8 (E19): an offer relayed from the
            // in-term leg leaves the in-term final response waiting for the
            // out-term answer — arm the glare state and the Timer-F-bounded
            // answer deadline (decision 8). A core-originated offer relayed to
            // the caller (fromInbound == false) completes the bodyless
            // re-INVITE relay instead: the in-term 200-with-offer goes out
            // here, so the deadline is disarmed. (The reverse-direction relay,
            // whose final response waits on the caller, is the other direction
            // of decision 8's bound and is not armed — the decision bounds the
            // out-term wait.)
            if (fromInbound)
            {
               record->inTermAnswerPending = true;
               record->inTermAnswerPendingMethod = method;
               record->inTermAnswerPendingSince = std::chrono::steady_clock::now();
            }
            else
            {
               record->inTermAnswerPending = false;
            }
            return;
         }
         catch (const std::exception&)
         {
            // No hanging in-dialog transaction (ADR-0029 decision 3): the
            // relay failed, so the received offer is finally answered with a
            // mapped 500 instead of the observed indefinite 100-only state.
            try
            {
               session->reject(500);
            }
            catch (const std::exception&)
            {
            }
            emitCallEvent(mState, "RESIP_RUNTIME_IN_DIALOG_RELAY_ERROR", "in",
                          method, 500, requestCallId, record->inboundCallId,
                          record->outboundCallId, {});
            return;
         }
      }
      if (!mState->transportConfig.acceptAllInvites || !mServerSession.isValid())
      {
         return;
      }
      if (mState->transportConfig.earlyCancelHarness)
      {
         return;
      }
      acceptHarnessSession(mServerSession, session);
   }
   void onOfferRequired(InviteSessionHandle session, const SipMessage& message) override
   {
      // See ADR-0029 (F-9): a bodyless in-dialog re-INVITE requests an offer
      // from this side; the relay mirrors it as requestOffer() on the peer leg
      // (DUM's re-INVITE-without-offer), and the peer's 200-carrying-offer is
      // relayed back through onOffer/onAnswer per the ADR-0029 chains.
      auto record = findForwardedCallByAnyId(message.header(h_CallId).value().c_str());
      if (record && record->established)
      {
         const std::string requestCallId = message.header(h_CallId).value().c_str();
         emitCallEvent(mState, "RESIP_RUNTIME_IN_DIALOG_REQUEST_RECEIVED", "in",
                       "INVITE", 0, requestCallId, record->inboundCallId,
                       record->outboundCallId, {});
         const bool fromInbound = requestCallId == record->inboundCallId;
         try
         {
            if (fromInbound)
            {
               if (!record->outboundSession.isValid())
               {
                  throw std::runtime_error("outbound session handle invalid");
               }
               record->outboundSession->requestOffer();
            }
            else
            {
               if (!record->inboundSession.isValid())
               {
                  throw std::runtime_error("inbound session handle invalid");
               }
               record->inboundSession->requestOffer();
            }
            emitCallEvent(mState, "RESIP_RUNTIME_IN_DIALOG_REQUEST_FORWARDED", "out",
                          "INVITE", 0,
                          fromInbound ? record->outboundCallId : record->inboundCallId,
                          record->inboundCallId, record->outboundCallId, {});
            // See ADR-0029 decisions 7/8 (E19): the bodyless in-term re-INVITE
            // relayed as requestOffer also leaves the in-term final response
            // (the 200-carrying-offer) waiting for the out-term leg — arm the
            // glare state and the answer deadline like the offer relay above.
            if (fromInbound)
            {
               record->inTermAnswerPending = true;
               record->inTermAnswerPendingMethod = "INVITE";
               record->inTermAnswerPendingSince = std::chrono::steady_clock::now();
            }
            return;
         }
         catch (const std::exception&)
         {
            try
            {
               session->reject(500);
            }
            catch (const std::exception&)
            {
            }
            emitCallEvent(mState, "RESIP_RUNTIME_IN_DIALOG_RELAY_ERROR", "in",
                          "INVITE", 500, requestCallId, record->inboundCallId,
                          record->outboundCallId, {});
            return;
         }
      }
      if (!mState->transportConfig.acceptAllInvites || !mServerSession.isValid())
      {
         return;
      }
      if (mState->transportConfig.earlyCancelHarness)
      {
         return;
      }
      acceptHarnessSession(mServerSession, session);
   }
   void onOfferRejected(InviteSessionHandle session, const SipMessage* message) override
   {
      // See ADR-0029 (F-9): during a bodyless-re-INVITE relay the peer leg may
      // hold an unanswered offer when the original side ACKs without an answer
      // (dispatchReceivedReinviteSentOffer → onOfferRejected). Complete the
      // peer's offer/answer with the current session SDP so no relayed
      // transaction is left hanging; failure leaves DUM's own stale-reinvite
      // handling as the backstop.
      auto record = findForwardedCallByAnyId(
         session.isValid() ? session->getCallId().c_str() : "");
      if (!record || !record->established)
      {
         return;
      }
      try
      {
         const bool rejectedOnInbound =
            record->inboundSession.isValid() && session->getCallId() == record->inboundSession->getCallId();
         if (rejectedOnInbound && record->outboundSession.isValid())
         {
            record->outboundSession->provideAnswer(record->outboundSession->getLocalSdp());
         }
         else if (!rejectedOnInbound && record->inboundSession.isValid())
         {
            // See ADR-0029 decisions 7/8 (E19): the out-term leg rejected the
            // relayed modification — the peer's offer/answer completes with the
            // current session SDP (the in-term final response goes out here),
            // so the glare state and the answer deadline are disarmed.
            record->inboundSession->provideAnswer(record->inboundSession->getLocalSdp());
            record->inTermAnswerPending = false;
         }
      }
      catch (const std::exception&)
      {
      }
      (void)message;
   }
   void onAckReceived(InviteSessionHandle, const SipMessage&) override
   {
      // Wire events (ADR-0031) surface ACKs at the transport boundary; the
      // DUM layer adds no separate ACK event.
   }
   void onReadyToSend(InviteSessionHandle session, SipMessage& message) override
   {
      // See ADR-0029 decision 7 (E19): the vendor DUM state machine answers the
      // RFC 3311 §5.2 glare conditions itself, with no handler callback —
      // 500 + Retry-After (Random % 10, i.e. 0-9 s) for a second offer-bearing
      // request while a received modification is unanswered (conditions ①/③,
      // InviteSession.cxx dispatchReceivedUpdateOrReinvite), and 491 while this
      // side's own offer is outstanding (condition ②, dispatchSentUpdate /
      // dispatchSentReinvite / dispatchSentReinviteNoOffer /
      // dispatchReceivedReinviteSentOffer). Every session-sent message crosses
      // onReadyToSend (DialogUsage::send), so the glare rejections are surfaced
      // to the REQ-F-8 event here. The bridge's own relay-failure 500s carry
      // no Retry-After and are not glare; the vendor's NIT-glare 500s
      // (MESSAGE/INFO) are out of the in-dialog modification surface.
      if (message.isResponse())
      {
         const int status = message.header(h_StatusLine).statusCode();
         const MethodTypes method = message.header(h_CSeq).method();
         const bool glare491 = status == 491;
         const bool glare500RetryAfter = status == 500 && message.exists(h_RetryAfter);
         if ((method == UPDATE || method == INVITE) && (glare491 || glare500RetryAfter))
         {
            const std::string callId = message.header(h_CallId).value().c_str();
            std::string inboundCallId;
            std::string outboundCallId;
            if (const auto record = findForwardedCallByAnyId(callId))
            {
               inboundCallId = record->inboundCallId;
               outboundCallId = record->outboundCallId;
            }
            emitCallEvent(mState, "RESIP_RUNTIME_IN_DIALOG_GLARE_REJECTED", "out",
                          getMethodName(method).c_str(), status, callId,
                          inboundCallId, outboundCallId, {},
                          glare491 ? "offer_outstanding" : "request_pending");
         }
      }
      // See ADR-0029 (F-9, bodyless UPDATE): DUM answers a bodyless UPDATE
      // session-locally (InviteSession::dispatchConnected case OnUpdate — no
      // handler callback exists to intercept it), and the stack-local 200
      // cannot be suppressed without a vendor patch. The cross-leg forward
      // therefore starts here: as the local 200 goes out, a re-INVITE-without-
      // offer (requestOffer) relays the session modification to the peer leg;
      // the peer's 200-carrying-offer is answered session-locally with the
      // current SDP (a bodyless UPDATE carries no SDP change). Wire events for
      // this message come from the transport-boundary handler, not here.
      // Deviation from ADR-0029's "UPDATE stays UPDATE" wording recorded for
      // review adjudication: DUM exposes no public API to originate an
      // in-dialog UPDATE (provideOffer sends a re-INVITE from Connected;
      // targetRefresh/sessionRefresh UPDATEs are internal session-timer
      // machinery).
      if (!session.isValid())
      {
         return;
      }
      auto record = findForwardedCallByAnyId(message.header(h_CallId).value().c_str());
      if (!record || !record->established || !message.isResponse())
      {
         return;
      }
      const int status = message.header(h_StatusLine).statusCode();
      if (status < 200 || status >= 300 || message.header(h_CSeq).method() != UPDATE)
      {
         return;
      }
      try
      {
         const std::string callId = message.header(h_CallId).value().c_str();
         const bool answeredOnInbound = callId == record->inboundCallId;
         if (answeredOnInbound && record->outboundSession.isValid())
         {
            record->outboundSession->requestOffer();
            record->localAnswerPendingOnOutbound = true;
         }
         else if (!answeredOnInbound && record->inboundSession.isValid())
         {
            record->inboundSession->requestOffer();
            record->localAnswerPendingOnInbound = true;
         }
      }
      catch (const std::exception&)
      {
      }
   }
   void onInfo(InviteSessionHandle, const SipMessage&) override {}
   void onInfoSuccess(InviteSessionHandle, const SipMessage&) override {}
   void onInfoFailure(InviteSessionHandle, const SipMessage&) override {}
   void onMessage(InviteSessionHandle, const SipMessage&) override {}
   void onMessageSuccess(InviteSessionHandle, const SipMessage&) override {}
   void onMessageFailure(InviteSessionHandle, const SipMessage&) override {}
   void onRefer(InviteSessionHandle, ServerSubscriptionHandle,
                const SipMessage&) override
   {
   }
   void onReferNoSub(InviteSessionHandle, const SipMessage&) override {}
   void onReferRejected(InviteSessionHandle, const SipMessage&) override {}
   void onReferAccepted(InviteSessionHandle, ClientSubscriptionHandle,
                       const SipMessage&) override
   {
   }

private:
   ListenerState* mState;
   DialogUsageManager* mDum{nullptr};
   ServerInviteSessionHandle mServerSession;
   std::unique_ptr<SipMessage> mInviteMessage;
   std::string mHarnessLocalTag;
   std::string mPeerContact;
   std::string mEstablishedCallId;
   bool mNotifiedEstablished{false};
   bool mPendingEstablishedNotify{false};
   // Outbound INVITE/answer copies backing the established-callback uac_leg
   // dict (checkpoint seam); the per-call relay state lives in ForwardedCall.
   std::unique_ptr<SipMessage> mOutboundInviteMessage;
   std::unique_ptr<SipMessage> mOutboundAnswerMessage;

   // See ADR-0029 (decision 5) / ADR-0030: per-Call-ID call records replace the
   // shared single-call fields (mForwardActive / mOutboundDialogSet /
   // mInboundByOutboundCallId / mOutboundByInboundCallId) for everything the
   // F-9 relay and F-11 CANCEL-forward need. One record per forwarded call,
   // registered at INVITE-SENT time, holding both legs' session context.
   struct ForwardedCall
   {
      std::string inboundCallId;
      std::string outboundCallId;
      std::unique_ptr<DialogSetId> outboundDialogSetId;
      std::shared_ptr<SipMessage> outboundInvite;
      ServerInviteSessionHandle inboundSession;
      ClientInviteSessionHandle outboundSession;
      bool established{false};
      bool outboundInviteFinalSeen{false};
      bool cancelForwarded{false};
      bool terminalCorrelationDone{false};
      bool localAnswerPendingOnInbound{false};
      bool localAnswerPendingOnOutbound{false};
      // See ADR-0029 decisions 7/8 (E19): set while an in-term session
      // modification (re-INVITE/UPDATE whose offer was relayed to the out-term
      // leg) still owes its final response upstream and that response waits
      // for the out-term answer. This is the glare state (RFC 3311 §5.2:
      // another offer-bearing request on the in-term leg while this is set is
      // glare) and the answer-deadline state (decision 8) in one flag — both
      // describe the same in-term pending offer/answer closure.
      bool inTermAnswerPending{false};
      std::string inTermAnswerPendingMethod;
      std::chrono::steady_clock::time_point inTermAnswerPendingSince{};
   };

   std::map<std::string, std::shared_ptr<ForwardedCall>> mCallsByInboundCallId;
   std::map<std::string, std::shared_ptr<ForwardedCall>> mCallsByOutboundCallId;

   std::shared_ptr<ForwardedCall> findForwardedCallByAnyId(const std::string& callId) const
   {
      if (callId.empty())
      {
         return nullptr;
      }
      const auto inbound = mCallsByInboundCallId.find(callId);
      if (inbound != mCallsByInboundCallId.end())
      {
         return inbound->second;
      }
      const auto outbound = mCallsByOutboundCallId.find(callId);
      if (outbound != mCallsByOutboundCallId.end())
      {
         return outbound->second;
      }
      return nullptr;
   }

   void registerForwardedCall(const std::shared_ptr<ForwardedCall>& record)
   {
      mCallsByInboundCallId[record->inboundCallId] = record;
      mCallsByOutboundCallId[record->outboundCallId] = record;
      // See ADR-0031: the wire-boundary handler resolves both leg ids from
      // this registry (it has no DUM record access of its own).
      if (mState != nullptr)
      {
         std::lock_guard<std::mutex> lock(mState->correlationMutex);
         mState->inboundForOutboundCallId[record->outboundCallId] = record->inboundCallId;
         mState->outboundForInboundCallId[record->inboundCallId] = record->outboundCallId;
      }
      // See ADR-0019: no native call-destroy callback covers every path, so
      // records are also reaped by cap eviction (same shape as the
      // peer-fingerprint maps).
      static constexpr std::size_t kMaxTrackedCalls = 2048;
      while (mCallsByInboundCallId.size() > kMaxTrackedCalls)
      {
         mCallsByInboundCallId.erase(mCallsByInboundCallId.begin());
      }
      while (mCallsByOutboundCallId.size() > kMaxTrackedCalls)
      {
         mCallsByOutboundCallId.erase(mCallsByOutboundCallId.begin());
      }
   }

   void eraseForwardedCall(const ForwardedCall& record)
   {
      mCallsByInboundCallId.erase(record.inboundCallId);
      mCallsByOutboundCallId.erase(record.outboundCallId);
      if (mState != nullptr)
      {
         std::lock_guard<std::mutex> lock(mState->correlationMutex);
         mState->inboundForOutboundCallId.erase(record.outboundCallId);
         mState->outboundForInboundCallId.erase(record.inboundCallId);
      }
   }

   // See ADR-0030: the downstream CANCEL forward. Two vehicle cases:
   // ①  the outbound INVITE transaction has seen a response (Proceeding) —
   //     the CANCEL goes through the stack transaction path
   //     (TransactionState::handleInternalCancel), which also stops the INVITE
   //     retransmissions and completes the transaction on the 487;
   // ②  zero downstream responses (Calling) — the stack REFUSES a TU CANCEL
   //     in Calling state (TransactionState.cxx L336: mIsAbandoned, no send;
   //     the exact probe-d branch-② defect, same shape as DUM's
   //     DialogSet::end() Initial→WaitingToEnd defer), so the CANCEL built
   //     from the wire-captured INVITE (real Via branch, ADR-0030) is
   //     raw-sent at the transport boundary, and a transaction-path CANCEL is
   //     also submitted: it transmits nothing in Calling state but marks the
   //     INVITE abandoned, which stops the retransmissions (TimerA guard).
   void forwardCancelDownstream(const ForwardedCall& record)
   {
      if (mDum == nullptr)
      {
         throw std::runtime_error("DUM unavailable for CANCEL forward");
      }
      std::shared_ptr<SipMessage> wireInvite;
      Tuple destination;
      TransportType transportType = UDP;
      if (mState != nullptr)
      {
         std::lock_guard<std::mutex> lock(mState->wireMutex);
         const auto capture = mState->wireInvitesByCallId.find(record.outboundCallId);
         if (capture != mState->wireInvitesByCallId.end())
         {
            wireInvite = capture->second.invite;
            destination = capture->second.destination;
            transportType = capture->second.transport;
         }
      }
      std::shared_ptr<SipMessage> cancel(
         Helper::makeCancel(wireInvite ? *wireInvite : *record.outboundInvite));
      if (!cancel)
      {
         throw std::runtime_error("Helper::makeCancel returned null");
      }

      const bool responseSeen = record.outboundSession.isValid();
      if (!responseSeen && wireInvite)
      {
         Transport* transport = transportType == TCP  ? (mState ? mState->tcpTransport : nullptr)
                                : transportType == TLS ? (mState ? mState->tlsTransport : nullptr)
                                                        : (mState ? mState->udpTransport : nullptr);
         if (transport == nullptr)
         {
            throw std::runtime_error("no transport for raw CANCEL send");
         }
         // Raw send at the transport boundary: bypasses the Calling-state
         // swallow so the CANCEL reaches the peer with zero downstream
         // responses. Single datagram, no transaction state created.
         Data encoded;
         {
            DataStream stream(encoded);
            cancel->encode(stream);
         }
         auto data = std::make_unique<SendData>(
            destination, Data(encoded.data(), encoded.size()), Data::Empty, Data::Empty);
         transport->send(std::move(data));
         // See ADR-0030 (branch ② forward) and review D3 (2026-11-02 补齐): this
         // datagram bypasses WireCaptureHandler (the handler is installed on the
         // stack transports; a raw SendData never crosses it), so its wire event
         // is emitted here — the same emitCallEvent construction path the
         // handler uses, with raw = the encoded CANCEL text the peer receives
         // (REQ-F-8 criterion 1). No double record, by design: the semantic
         // OUTBOUND_CANCEL_FORWARD below carries no raw and never enters the
         // wire-event surface (two distinct surfaces for one forward), and the
         // transaction-path CANCEL submitted after this transmits nothing in
         // Calling state (the swallow above), so WireCaptureHandler sees no
         // second CANCEL; the Proceeding case ① goes entirely through the stack
         // (captured by the handler) and never enters this branch.
         emitCallEvent(mState, "RESIP_RUNTIME_WIRE_OUT", "out", "CANCEL", 0,
                       record.outboundCallId, record.inboundCallId, record.outboundCallId,
                       encodeSipRaw(*cancel));
      }

      // Transaction-path CANCEL: transmits (Proceeding) or marks the INVITE
      // abandoned (Calling — stops retransmissions without a second wire
      // CANCEL). Built from the wire copy so the branch matches the INVITE.
      mDum->send(std::shared_ptr<SipMessage>(
         dynamic_cast<SipMessage*>(cancel->clone())));
   }
};

void markReady(ListenerState* state, const std::string& startupError = {})
{
   {
      std::lock_guard<std::mutex> lock(state->mutex);
      state->startupError = startupError;
      state->ready = true;
   }
   state->readyCondition.notify_all();
}

void recordWorkerError(ListenerState* state, const std::string& message)
{
   {
      std::lock_guard<std::mutex> lock(state->mutex);
      if (!state->ready)
      {
         state->startupError = message;
         state->ready = true;
      }
      else
      {
         state->workerError = message;
      }
   }
   state->readyCondition.notify_all();
   std::cerr << "RESIP_RUNTIME_WORKER_ERROR message=" << message << std::endl;
}

void runListener(ListenerState* state)
{
   try
   {
      Log::initialize(Log::Cout, Log::None, Data("as_platform_resip_runtime"));
      const TransportConfig& config = state->transportConfig;

      std::unique_ptr<SipStack> stackPtr;
      if (config.enableTls)
      {
         SipStackOptions options;
         Security* security = new Security();
         if (!config.caPath.empty())
         {
            security->addCAFile(Data(config.caPath.c_str()));
         }
         options.mSecurity = security;
         stackPtr = std::make_unique<SipStack>(options);
      }
      else
      {
         stackPtr = std::make_unique<SipStack>();
      }

      SipStack& stack = *stackPtr;
      state->stack = &stack;

      const Data bindAddress(config.bindAddress.c_str());
      const Data advertisedAddress(config.advertisedAddress.c_str());

      int udpPort = 0;
      const auto wireHandler = std::make_shared<WireCaptureHandler>(state);
      if (config.enableUdp)
      {
         Transport* udpTransport =
            stack.addTransport(UDP, config.udpPort, V4, StunDisabled, bindAddress);
         if (udpTransport == nullptr)
         {
            throw std::runtime_error("addTransport(UDP) returned null");
         }
         udpTransport->addSipMessageLoggingHandler(wireHandler);
         state->udpTransport = udpTransport;
         udpPort = udpTransport->port();
         if (udpPort <= 0)
         {
            throw std::runtime_error("failed to resolve bound UDP port");
         }
      }

      int tcpPort = 0;
      if (config.enableTcp)
      {
         Transport* tcpTransport =
            stack.addTransport(TCP, config.tcpPort, V4, StunDisabled, bindAddress);
         if (tcpTransport == nullptr)
         {
            throw std::runtime_error("addTransport(TCP) returned null");
         }
         tcpTransport->addSipMessageLoggingHandler(wireHandler);
         state->tcpTransport = tcpTransport;
         tcpPort = tcpTransport->port();
         if (tcpPort <= 0)
         {
            throw std::runtime_error("failed to resolve bound TCP port");
         }
      }

      int tlsPort = 0;
      if (config.enableTls)
      {
         SecurityTypes::TlsClientVerificationMode verificationMode = SecurityTypes::None;
         if (config.requireClientCertificate)
         {
            verificationMode = SecurityTypes::Mandatory;
         }
         else if (config.requestClientCertificate)
         {
            verificationMode = SecurityTypes::Optional;
         }
         Transport* tlsTransport = stack.addTransport(
            TLS,
            config.tlsPort,
            V4,
            StunDisabled,
            bindAddress,
            advertisedAddress,
            Data::Empty,
            SecurityTypes::SSLv23,
            0,
            Data(config.certificatePath.c_str()),
            Data(config.privateKeyPath.c_str()),
            verificationMode);
         if (tlsTransport == nullptr)
         {
            throw std::runtime_error("addTransport(TLS) returned null");
         }
         tlsPort = tlsTransport->port();
         if (tlsPort <= 0)
         {
            throw std::runtime_error("failed to resolve bound TLS port");
         }
         tlsTransport->addSipMessageLoggingHandler(wireHandler);
         state->tlsTransport = tlsTransport;
         TlsBaseTransport* tlsBase = dynamic_cast<TlsBaseTransport*>(tlsTransport);
         if (tlsBase == nullptr)
         {
            throw std::runtime_error("TLS transport is not TlsBaseTransport");
         }
         SSL_CTX* sslContext = tlsBase->getCtx();
         if (sslContext == nullptr)
         {
            throw std::runtime_error("TLS transport returned null SSL_CTX");
         }
         SSL_CTX_set_ex_data(sslContext, listenerStateSslCtxExIndex(), state);
         SSL_CTX_set_verify(
            sslContext, SSL_CTX_get_verify_mode(sslContext), peerFingerprintVerifyCallback);
      }

      if (!config.enableUdp && !config.enableTcp && !config.enableTls)
      {
         throw std::runtime_error("at least one of UDP, TCP, or TLS transport must be enabled");
      }

      MinimalInviteSessionHandler handler(state);
      state->sessionHandler = &handler;
      DialogUsageManager dum(stack);
      handler.setDum(dum);

      auto profile = std::make_shared<MasterProfile>();
      profile->clearSupportedSchemes();
      profile->addSupportedScheme("sip");
      const bool useTlsContact = config.enableTls && tlsPort > 0 &&
                                 (config.tlsOnly || !config.enableUdp);
      const bool useTcpContact =
         !useTlsContact && config.enableTcp && tcpPort > 0 && !config.enableUdp;
      if (config.enableTls && tlsPort > 0)
      {
         profile->addSupportedScheme("sips");
      }
      const int contactPort = useTlsContact ? tlsPort : (useTcpContact ? tcpPort : udpPort);
      const Data contactScheme = useTlsContact ? Data("sips") : Data("sip");
      Data contact =
         contactScheme + ":as-runtime@" + advertisedAddress + ":" + Data(contactPort);
      if (useTcpContact)
      {
         contact += ";transport=tcp";
      }
      profile->setOverrideHostAndPort(Uri(contact));
      profile->setDefaultFrom(NameAddr(contact));
      profile->setOutboundDecorator(std::make_shared<TransportContactDecorator>());
      dum.setMasterProfile(profile);
      dum.setInviteSessionHandler(&handler);
      dum.setAppDialogSetFactory(std::make_unique<MinimalAppDialogSetFactory>());

      state->tlsPort = tlsPort;
      state->tcpPort = tcpPort;
      if (useTlsContact)
      {
         state->serverPort = tlsPort;
      }
      else if (udpPort > 0)
      {
         state->serverPort = udpPort;
      }
      else
      {
         state->serverPort = tcpPort;
      }
      markReady(state);
      if (udpPort > 0)
      {
         std::cout << "RESIP_RUNTIME_LISTENING address=" << config.bindAddress
                   << " advertised=" << config.advertisedAddress << " udp_port=" << udpPort
                   << std::endl;
      }
      if (tcpPort > 0)
      {
         std::cout << "RESIP_RUNTIME_LISTENING address=" << config.bindAddress
                   << " advertised=" << config.advertisedAddress << " tcp_port=" << tcpPort
                   << std::endl;
      }
      if (tlsPort > 0)
      {
         std::cout << "RESIP_RUNTIME_LISTENING address=" << config.bindAddress
                   << " advertised=" << config.advertisedAddress << " tls_port=" << tlsPort
                   << std::endl;
      }

      while (!state->stopRequested.load())
      {
         if (state->reloadCertificatesRequested.exchange(false))
         {
            stack.reloadCertificates();
            std::cout << "RESIP_RUNTIME_RELOAD_CERTIFICATES invoked" << std::endl;
         }
         stack.process(50);
         while (dum.process())
         {
         }
         if (state->sessionHandler != nullptr)
         {
            state->sessionHandler->consumePendingEstablishedNotify();
            // See ADR-0029 decision 8 (E19): the in-term relay answer deadline
            // (16 s, half of the UAC's Timer F) is checked on this loop cadence.
            state->sessionHandler->checkInTermRelayAnswerDeadline();
         }
      }
      state->stack = nullptr;
   }
   catch (const std::exception& error)
   {
      state->stack = nullptr;
      recordWorkerError(state, error.what());
   }
   catch (...)
   {
      state->stack = nullptr;
      recordWorkerError(state, "unknown C++ exception in resip runtime worker");
   }
}

void stopAndJoin(ListenerState* state)
{
   state->stopRequested.store(true);
   if (state->worker.joinable())
   {
      Py_BEGIN_ALLOW_THREADS
      state->worker.join();
      Py_END_ALLOW_THREADS
   }
}

ListenerState* getState(PyObject* capsule)
{
   return static_cast<ListenerState*>(PyCapsule_GetPointer(capsule, kCapsuleName));
}

void capsuleDestructor(PyObject* capsule)
{
   ListenerState* state = getState(capsule);
   if (state == nullptr)
   {
      PyErr_Clear();
      return;
   }
   stopAndJoin(state);
   Py_XDECREF(state->callback);
   Py_XDECREF(state->establishedCallback);
   Py_XDECREF(state->terminatedCallback);
   Py_XDECREF(state->eventCallback);
   delete state;
}

PyObject* startListener(PyObject*, PyObject* args)
{
   PyObject* callback = nullptr;
   PyObject* configObject = nullptr;
   PyObject* establishedCallback = nullptr;
   PyObject* terminatedCallback = nullptr;
   PyObject* eventCallback = nullptr;
   // See ADR-0031: the optional fifth argument is the structured event
   // callback; the 2-arg (on_invite, config) and 4-arg (+established,
   // +terminated) call shapes remain valid.
   if (!PyArg_ParseTuple(args, "O|OOOO:start", &callback, &configObject, &establishedCallback,
                         &terminatedCallback, &eventCallback))
   {
      return nullptr;
   }
   if (!PyCallable_Check(callback))
   {
      PyErr_SetString(PyExc_TypeError, "callback must be callable");
      return nullptr;
   }
   if (establishedCallback != nullptr && establishedCallback != Py_None &&
       !PyCallable_Check(establishedCallback))
   {
      PyErr_SetString(PyExc_TypeError, "on_dialog_established must be callable or None");
      return nullptr;
   }
   if (terminatedCallback != nullptr && terminatedCallback != Py_None &&
       !PyCallable_Check(terminatedCallback))
   {
      PyErr_SetString(PyExc_TypeError, "on_dialog_terminated must be callable or None");
      return nullptr;
   }
   if (eventCallback != nullptr && eventCallback != Py_None &&
       !PyCallable_Check(eventCallback))
   {
      PyErr_SetString(PyExc_TypeError, "on_event must be callable or None");
      return nullptr;
   }

   auto* state = new ListenerState(callback);
   if (!parseTransportConfig(configObject, state->transportConfig))
   {
      delete state;
      return nullptr;
   }
   if (state->transportConfig.enableTls &&
       (state->transportConfig.certificatePath.empty() ||
        state->transportConfig.privateKeyPath.empty()))
   {
      delete state;
      PyErr_SetString(PyExc_ValueError, "enable_tls requires certificate_path and private_key_path");
      return nullptr;
   }
   Py_INCREF(callback);
   if (establishedCallback != nullptr && establishedCallback != Py_None)
   {
      Py_INCREF(establishedCallback);
      state->establishedCallback = establishedCallback;
   }
   if (terminatedCallback != nullptr && terminatedCallback != Py_None)
   {
      Py_INCREF(terminatedCallback);
      state->terminatedCallback = terminatedCallback;
   }
   if (eventCallback != nullptr && eventCallback != Py_None)
   {
      Py_INCREF(eventCallback);
      state->eventCallback = eventCallback;
   }
   try
   {
      state->worker = std::thread(runListener, state);
   }
   catch (const std::exception& error)
   {
      Py_DECREF(callback);
      delete state;
      PyErr_SetString(PyExc_RuntimeError, error.what());
      return nullptr;
   }

   bool ready = false;
   Py_BEGIN_ALLOW_THREADS
   {
      std::unique_lock<std::mutex> lock(state->mutex);
      ready = state->readyCondition.wait_for(
         lock, std::chrono::seconds(5), [state]() { return state->ready; });
   }
   Py_END_ALLOW_THREADS

   std::string startupError;
   int serverPort = 0;
   if (ready)
   {
      std::lock_guard<std::mutex> lock(state->mutex);
      startupError = state->startupError;
      serverPort = state->serverPort;
   }
   if (!ready || !startupError.empty() || serverPort <= 0)
   {
      stopAndJoin(state);
      Py_DECREF(callback);
      delete state;
      const std::string message =
         ready ? startupError : "resip runtime listener startup timed out";
      PyErr_SetString(PyExc_RuntimeError, message.c_str());
      return nullptr;
   }

   PyObject* capsule = PyCapsule_New(state, kCapsuleName, capsuleDestructor);
   if (capsule == nullptr)
   {
      stopAndJoin(state);
      Py_DECREF(callback);
      delete state;
   }
   return capsule;
}

PyObject* stopListener(PyObject*, PyObject* args)
{
   PyObject* capsule = nullptr;
   if (!PyArg_ParseTuple(args, "O:stop", &capsule))
   {
      return nullptr;
   }
   ListenerState* state = getState(capsule);
   if (state == nullptr)
   {
      return nullptr;
   }

   stopAndJoin(state);
   Py_XDECREF(state->callback);
   state->callback = nullptr;
   Py_XDECREF(state->establishedCallback);
   state->establishedCallback = nullptr;
   Py_XDECREF(state->terminatedCallback);
   state->terminatedCallback = nullptr;
   Py_XDECREF(state->eventCallback);
   state->eventCallback = nullptr;

   std::string workerError;
   const int serverPort = state->serverPort;
   {
      std::lock_guard<std::mutex> lock(state->mutex);
      workerError = state->workerError;
   }

   PyObject* result = PyDict_New();
   if (result == nullptr)
   {
      return nullptr;
   }
   const bool ok = addDictItem(result, "server_port", PyLong_FromLong(serverPort)) &&
                   addDictItem(
                      result, "worker_error",
                      PyUnicode_FromStringAndSize(
                         workerError.data(), static_cast<Py_ssize_t>(workerError.size())));
   if (!ok)
   {
      Py_DECREF(result);
      return nullptr;
   }
   return result;
}

PyObject* reloadCertificates(PyObject*, PyObject* args)
{
   PyObject* capsule = nullptr;
   if (!PyArg_ParseTuple(args, "O:reload_certificates", &capsule))
   {
      return nullptr;
   }
   ListenerState* state = getState(capsule);
   if (state == nullptr)
   {
      return nullptr;
   }
   state->reloadCertificatesRequested.store(true);
   Py_RETURN_NONE;
}

PyObject* getPort(PyObject*, PyObject* args)
{
   PyObject* capsule = nullptr;
   if (!PyArg_ParseTuple(args, "O:get_port", &capsule))
   {
      return nullptr;
   }
   ListenerState* state = getState(capsule);
   if (state == nullptr)
   {
      return nullptr;
   }
   return PyLong_FromLong(state->serverPort);
}

PyObject* getTlsPort(PyObject*, PyObject* args)
{
   PyObject* capsule = nullptr;
   if (!PyArg_ParseTuple(args, "O:get_tls_port", &capsule))
   {
      return nullptr;
   }
   ListenerState* state = getState(capsule);
   if (state == nullptr)
   {
      return nullptr;
   }
   return PyLong_FromLong(state->tlsPort);
}

PyObject* getTcpPort(PyObject*, PyObject* args)
{
   PyObject* capsule = nullptr;
   if (!PyArg_ParseTuple(args, "O:get_tcp_port", &capsule))
   {
      return nullptr;
   }
   ListenerState* state = getState(capsule);
   if (state == nullptr)
   {
      return nullptr;
   }
   return PyLong_FromLong(state->tcpPort);
}

PyMethodDef methods[] = {
   {"start", startListener, METH_VARARGS,
    "Start DUM listener on 127.0.0.1:0; callback(peer_dict, sip_summary) -> status."},
   {"stop", stopListener, METH_VARARGS, "Stop and join the listener worker."},
   {"get_port", getPort, METH_VARARGS, "Return the primary bound port for a listener capsule."},
   {"get_tls_port", getTlsPort, METH_VARARGS, "Return the bound TLS port (0 when disabled)."},
   {"get_tcp_port", getTcpPort, METH_VARARGS, "Return the bound TCP port (0 when disabled)."},
   {"reload_certificates", reloadCertificates, METH_VARARGS,
    "Request SipStack::reloadCertificates on the listener worker thread."},
   {nullptr, nullptr, 0, nullptr},
};

PyModuleDef module = {
   PyModuleDef_HEAD_INIT,
   "_resip_runtime",
   "reSIProcate DUM ingress listener for as_platform (M2 P2c).",
   -1,
   methods,
};

}  // namespace

PyMODINIT_FUNC PyInit__resip_runtime()
{
   return PyModule_Create(&module);
}
