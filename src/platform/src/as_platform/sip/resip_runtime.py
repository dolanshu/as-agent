# Inhouse-IMS-AS — Copyright 2026 Dolan Shu <dolan.d.shu@gmail.com>, Apache-2.0
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.

"""Product-path reSIProcate listener wired to ingress gate and decide().

The native extension (``_resip_runtime``) runs SipStack + DUM on a background
thread. Python supplies ``on_invite(peer_dict, sip_summary) -> status_code``;
:class:`ResipRuntimeListener` implements that callback with
:class:`~as_platform.sip.ingress.TransportIngressGate` and :func:`decide`.
"""

from __future__ import annotations

import importlib
import importlib.machinery
import json
import logging
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

from as_platform.decision import Decision, DecisionAction, RuleSet, decide
from as_platform.sip.adapter import SipRequestView, to_decision_request
from as_platform.sip.call_controller import (
    CallController,
    ControllerEffect,
    LegId,
    RejectInboundLeg,
    StartOutboundInvite,
)
from as_platform.sip.ingress import TransportIngressGate, reject_plaintext_when_tls_required
from as_platform.sip.resip_runtime_log_contract import (
    ResipRuntimeLogEvent,
    parse_resip_runtime_log_line,
)
from as_platform.sip.transport import PeerIdentity, TransportSeam
from as_platform.trace.record import CallTraceRecord
from as_platform.trace.sink import TraceSink

_INGRESS_DENIED_STATUS = 403
_FORWARD_WIRE_STATUS = 0
_DEFAULT_BUILD_DIR = Path(__file__).resolve().parents[3] / "native" / "resip_runtime" / "build"

# Native worker console lines bypass Python logging (see ADR-0019); forwarders
# emit them as JSON here so REQ-NF-13 assertions hang on stable records.
# See ADR-0005.
_native_log = logging.getLogger(__name__ + ".native")


def _emit_nf13_record(record: dict[str, Any]) -> None:
    """Log one REQ-NF-13-shaped native-event record on the native log path.

    The single production emitter for native call-event records: the retained
    stdout-line pump (``emit_native_log_event``) and the structured native
    event callback (``ResipRuntimeListener._on_event``, ADR-0031) both land
    here, so the NF-13 record shape has exactly one writer.
    """
    _native_log.info(json.dumps(record, sort_keys=True))


def _nf13_record(
    event: str,
    fields: dict[str, str],
    *,
    timestamp: float | None,
    trace_id: str | None,
    call_id: str | None,
    direction: str | None,
    method: str | None,
    level: str,
) -> dict[str, Any]:
    """Build the REQ-NF-13 native-event record dict (shape per ADR-0031)."""
    return {
        "timestamp": timestamp if timestamp is not None else time.time(),
        "level": level,
        "trace_id": trace_id if trace_id is not None else call_id,
        "call_id": call_id,
        "direction": direction,
        "method": method,
        "native_event": event,
        "native_fields": fields,
    }


def emit_native_log_event(
    line: str,
    *,
    timestamp: float | None = None,
    trace_id: str | None = None,
) -> ResipRuntimeLogEvent | None:
    """Parse one ``RESIP_RUNTIME_*`` console line and emit its JSON log record."""
    event = parse_resip_runtime_log_line(line)
    if event is None:
        return None
    nf13 = event.to_nf13_fields()
    _emit_nf13_record(
        _nf13_record(
            event.event,
            event.fields,
            timestamp=timestamp,
            trace_id=trace_id,
            call_id=nf13["call_id"],
            direction=nf13["direction"],
            method=nf13["method"],
            level=str(nf13["level"]),
        )
    )
    return event


def _extension_build_dir() -> Path:
    override = os.environ.get("AS_RESIP_RUNTIME_BUILD")
    if override:
        return Path(override)
    return _DEFAULT_BUILD_DIR


def load_resip_runtime_extension() -> ModuleType | None:
    """Import ``_resip_runtime`` when the cmake module is on disk."""
    build_dir = _extension_build_dir()
    suffixes = importlib.machinery.EXTENSION_SUFFIXES
    candidates = [build_dir / f"_resip_runtime{suffix}" for suffix in suffixes]
    candidates.append(build_dir / "_resip_runtime.so")
    module_path = next((path for path in candidates if path.is_file()), None)
    if module_path is None:
        return None

    build_str = str(build_dir)
    if build_str not in sys.path:
        sys.path.insert(0, build_str)

    return importlib.import_module("_resip_runtime")


def sip_summary_to_view(summary: dict[str, Any]) -> SipRequestView:
    """Build a boundary view from fields parsed by the native binding."""
    body = summary.get("body", b"")
    if isinstance(body, str):
        body = body.encode("utf-8")
    return SipRequestView(
        method=str(summary["method"]),
        request_uri=str(summary["request_uri"]),
        call_id=str(summary["call_id"]),
        calling_number=str(summary["calling_number"]),
        called_number=str(summary["called_number"]),
        body=bytes(body),
    )


def summary_body_text(summary: dict[str, Any]) -> str:
    """Return the raw body text the native bridge carries, for a trace payload.

    The bridge's ``sip_summary`` hands Python parsed fields plus the raw body —
    not the raw wire text (``runtime_module.cxx`` ``buildSipSummary``) — so the
    body is what the capture boundary can honestly record. Reconstructing a
    full SIP message from the parsed fields would invent a serializer, which
    this seam deliberately does not do (AGENT.md §5). See lld.md §6.1,
    ADR-0028.

    Args:
        summary: The dict the native binding built for one request.

    Returns:
        The body text, decoded leniatively from UTF-8.
    """
    body = summary.get("body", b"")
    if isinstance(body, str):
        return body
    return bytes(body).decode("utf-8", errors="replace")


def status_code_from_controller_effects(effects: tuple[ControllerEffect, ...]) -> int:
    """Map the first controller effect to a UAS status for the runtime binding."""
    if not effects:
        return 500
    effect = effects[0]
    if isinstance(effect, RejectInboundLeg):
        return effect.sip_status
    if isinstance(effect, StartOutboundInvite):
        return _FORWARD_WIRE_STATUS
    return 500


def invite_callback_result(
    effects: tuple[ControllerEffect, ...],
) -> int | dict[str, object]:
    """Return value for the native ``on_invite`` callback (int or forward dict)."""
    if not effects:
        return 500
    effect = effects[0]
    if isinstance(effect, RejectInboundLeg):
        return effect.sip_status
    if isinstance(effect, StartOutboundInvite):
        return {"status": _FORWARD_WIRE_STATUS, "route_target": effect.route_target}
    return 500


def _hooked_decision(decision: Decision, called_number: str, transport: str) -> Decision:
    """Replace a forward target when ``AS_SIP_ROUTE_HOOK`` names a use-case module.

    The kernel does not import applications. A use case (translation) supplies
    ``route_target(decision, called_number, transport)`` and this callback loads
    it by the environment name. Absent hook, or a hook that returns ``None``,
    leaves ``decision.target`` unchanged.
    """
    name = os.environ.get("AS_SIP_ROUTE_HOOK", "").strip()
    if not name:
        return decision
    if decision.action not in {DecisionAction.FORWARD, DecisionAction.TRANSLATE}:
        return decision
    module = importlib.import_module(name)
    route = module.route_target(decision, called_number, transport)
    if route is None:
        return decision
    if not isinstance(route, str) or not route.strip():
        raise TypeError("AS_SIP_ROUTE_HOOK route_target must return a SIP URI or None")
    return Decision(
        action=decision.action,
        target=route.strip(),
        reason_code=decision.reason_code,
        matched_rule_id=decision.matched_rule_id,
    )


def controller_effects_for_inbound_invite(
    controller: CallController,
    inbound_call_id: str,
    decision: Decision,
) -> tuple[ControllerEffect, ...]:
    """Run ``decide()`` output through the product :class:`CallController`."""
    inbound = LegId(call_id=inbound_call_id)
    return controller.on_inbound_invite_from_decision(inbound, decision)


def peer_dict_to_identity(peer: dict[str, Any]) -> PeerIdentity:
    """Translate the native peer dict into :class:`PeerIdentity`."""
    certificate_id = peer.get("certificate_id")
    if certificate_id is not None:
        certificate_id = str(certificate_id)
    return PeerIdentity(
        address=str(peer["address"]),
        port=int(peer["port"]),
        certificate_id=certificate_id,
    )


class ResipRuntimeListener:
    """reSIProcate DUM listener that enforces ingress policy then calls ``decide()``."""

    def __init__(
        self,
        gate: TransportIngressGate,
        rules: RuleSet,
        *,
        tls_only: bool = False,
        enable_tcp: bool = False,
        received_at: Callable[[], float] | None = None,
        extension: ModuleType | None = None,
        on_overlap_started: Callable[[], None] | None = None,
        accept_all_invites: bool = False,
        early_cancel_harness: bool = False,
        call_controller: CallController | None = None,
        trace_sink: TraceSink | None = None,
        on_dialog_established: Callable[[dict[str, Any]], None] | None = None,
        on_dialog_terminated: Callable[[str], None] | None = None,
        bind_address: str = "127.0.0.1",
        advertised_address: str = "127.0.0.1",
        on_connection_closed: Callable[[str], None] | None = None,
        enable_udp: bool = True,
        udp_port: int = 0,
        tcp_port: int = 0,
        tls_port: int = 0,
    ) -> None:
        """Configure gate, rules, and optional clock injection for decide().

        Args:
            gate: Ingress gate consulted before ``decide()``.
            rules: Routing policy for inbound INVITEs.
            received_at: Callable returning ``received_at`` for ``decide()``; defaults
                to :func:`time.time` at the IO boundary.
            extension: Pre-loaded ``_resip_runtime`` module (tests); loaded on
                :meth:`start` when omitted.
            on_overlap_started: Optional overlap hook; defaults to calling native
                ``reload_certificates`` on the running listener when built.
            tls_only: When ``True``, bind only a TLS listener (no UDP) and reject
                plaintext transports at ingress.
            enable_tcp: When ``True`` and not ``tls_only``, also bind a TCP listener
                (mirrors testbed ``resip_probe --tcp``).
            accept_all_invites: Testbed-only harness mode: after ingress policy passes,
                complete the UAS 100/180/200/ACK path with minimal SDP (native DUM).
            early_cancel_harness: With ``accept_all_invites``, hold early dialog (no 200)
                so inbound CANCEL yields 487 (E1 S4 shape).
            call_controller: Cross-leg controller for the product path; defaults to a new
                :class:`~as_platform.sip.call_controller.CallController` when omitted.
            trace_sink: Optional call-trace sink; when set, inbound requests and leg
                terminations are captured for ``GET /api/v1/traces/{call_id}`` (lld.md
                §6.1, ADR-0028). ``None`` (the default) captures nothing. Sink calls
                never block and never raise into this callback.
            on_dialog_established: Optional native hook when a UAS dialog becomes established
                (accept-all harness / checkpoint seam).
            on_dialog_terminated: Optional native hook with the UAS Call-ID when the dialog ends.
            bind_address: Local socket bind address passed to the native stack.
            advertised_address: Contact/SDP address advertised to peers.
            on_connection_closed: Optional hook when a transport connection closes (connection_id).
            enable_udp: Bind a UDP listener. ``False`` leaves TCP or TLS as the contact.
            udp_port: UDP bind port. ``0`` asks the kernel for an ephemeral port.
            tcp_port: TCP bind port. ``0`` is ephemeral. Ignored when TCP is off.
            tls_port: TLS bind port. ``0`` is ephemeral. Ignored when TLS is off.
        """
        self._gate = gate
        self._rules = rules
        self._tls_only = tls_only
        self._enable_tcp = enable_tcp
        self._enable_udp = enable_udp
        self._udp_port = udp_port
        self._tcp_port_config = tcp_port
        self._tls_port_config = tls_port
        self._accept_all_invites = accept_all_invites
        self._early_cancel_harness = early_cancel_harness
        self._call_controller = call_controller if call_controller is not None else CallController()
        self._trace_sink = trace_sink
        self._received_at = received_at or time.time
        self._extension = extension
        self._on_overlap_started = on_overlap_started
        self._on_dialog_established = on_dialog_established
        self._on_dialog_terminated = on_dialog_terminated
        self._bind_address = bind_address
        self._advertised_address = advertised_address
        self._on_connection_closed = on_connection_closed
        self._last_connection_id: str | None = None
        self._handle: Any = None
        self._port: int | None = None
        self._tls_port: int | None = None
        self._tcp_port: int | None = None

    @property
    def port(self) -> int:
        """Bound primary listen port after :meth:`start` (UDP, or TLS when ``tls_only``)."""
        if self._port is None:
            raise RuntimeError("ResipRuntimeListener is not started")
        return self._port

    @property
    def tls_port(self) -> int | None:
        """Bound TLS port when TLS transport is enabled; ``None`` if not started or no TLS."""
        return self._tls_port

    @property
    def tcp_port(self) -> int | None:
        """Bound TCP port when TCP transport is enabled; ``None`` if not started or no TCP."""
        return self._tcp_port

    def _reload_certificates_on_overlap(self) -> None:
        if self._handle is None or self._extension is None:
            return
        reload_fn = getattr(self._extension, "reload_certificates", None)
        if reload_fn is None:
            return
        reload_fn(self._handle)

    def _tls_plaintext_rejected(self) -> bool:
        seam = self._gate.current_seam()
        return self._tls_only or seam.tls.require_client_certificate

    def _native_transport_config(self, seam: TransportSeam) -> dict[str, Any]:
        tls = seam.tls
        cert_path = Path(tls.certificate_path)
        key_path = Path(tls.private_key_path)
        enable_tls = bool(
            tls.certificate_path.strip()
            and tls.private_key_path.strip()
            and cert_path.is_file()
            and key_path.is_file()
        )
        request_client_certificate = bool(seam.peer_policy.allowed_certificate_ids)
        return {
            "enable_udp": self._enable_udp and not self._tls_only,
            "enable_tcp": self._enable_tcp and not self._tls_only,
            "enable_tls": enable_tls,
            "tls_only": self._tls_only,
            "require_client_certificate": tls.require_client_certificate,
            "request_client_certificate": request_client_certificate,
            "accept_all_invites": self._accept_all_invites,
            "early_cancel_harness": self._early_cancel_harness,
            "certificate_path": tls.certificate_path,
            "private_key_path": tls.private_key_path,
            "ca_path": tls.ca_path or "",
            "bind_address": self._bind_address,
            "advertised_address": self._advertised_address,
            "udp_port": self._udp_port,
            "tcp_port": self._tcp_port_config,
            "tls_port": self._tls_port_config,
        }

    def _on_invite(
        self, peer_dict: dict[str, Any], sip_summary: dict[str, Any]
    ) -> int | dict[str, object]:
        transport = str(peer_dict.get("transport", "udp"))
        if reject_plaintext_when_tls_required(self._tls_plaintext_rejected(), transport):
            return _INGRESS_DENIED_STATUS

        peer = peer_dict_to_identity(peer_dict)
        connection_id = peer_dict.get("connection_id")
        if connection_id is not None:
            connection_id = str(connection_id)
            self._gate.register_connection(connection_id)
            self._last_connection_id = connection_id
        else:
            self._last_connection_id = None
        if not self._gate.check_peer(peer, connection_id=connection_id):
            return _INGRESS_DENIED_STATUS

        if self._accept_all_invites:
            return 0

        view = sip_summary_to_view(sip_summary)
        # Capture the inbound request for the call trace before the decision, so
        # rejected calls trace too. The payload is the raw body the bridge hands
        # Python; full raw wire text is not surfaced by the native binding yet,
        # and this seam does not invent a serializer (AGENT.md §5). lld §6.1.
        # LOW-4 (2026-11-01 review): read the wiring-layer clock ONCE and reuse it
        # for both the trace record and decide()'s received_at, so the two cannot
        # diverge. (When the feature is off, _emit_trace_message returns before
        # touching the sink, but the summary parse still happens — the disabled
        # path is near-zero, not literally zero, cost; LOW-3.)
        received_at = self._received_at()
        self._emit_trace_message(
            direction="in",
            call_id=view.call_id,
            method=view.method,
            payload=summary_body_text(sip_summary),
            at=received_at,
        )
        decision = decide(to_decision_request(view, received_at), self._rules)
        try:
            decision = _hooked_decision(decision, view.called_number, transport)
        except Exception:
            logging.exception("SIP route hook failed")
            return 500
        effects = controller_effects_for_inbound_invite(
            self._call_controller,
            view.call_id,
            decision,
        )
        return invite_callback_result(effects)

    def _on_event(self, event: dict[str, Any]) -> None:
        """Structured native event callback (ADR-0031; the product event path).

        Invoked from DUM callback threads, so it obeys the non-blocking
        discipline (AGENT.md §5): bounded work, no socket, fan-out only through
        the two non-blocking seams below, and it never raises into the native
        caller. The initial inbound INVITE is intentionally absent — it is
        captured by the existing ``_on_invite`` trace seam, and a second event
        would double-record it.

        Args:
            event: One occurrence dict from the native bridge: ``event``,
                ``direction`` (``in``/``out``), ``method``, ``status``
                (responses), ``call_id`` (the leg the message belongs to), plus
                ``inbound_call_id``/``outbound_call_id`` when the cross-leg
                mapping is known and ``raw`` wire text when the bridge could
                obtain it.
        """
        try:
            name = str(event.get("event", ""))
            fields = {
                key: str(event[key])
                for key in ("status", "inbound_call_id", "outbound_call_id", "reason")
                if event.get(key) is not None
            }
            call_id = str(event.get("call_id") or "")
            self._emit_nf13_record(
                name,
                fields,
                call_id=call_id or None,
                direction=str(event["direction"]) if event.get("direction") else None,
                method=str(event["method"]) if event.get("method") else None,
                level="error" if name.endswith("_ERROR") else "info",
            )
            raw = event.get("raw")
            if isinstance(raw, str) and raw:
                # See ADR-0031 (F-3): outbound (and received) raw wire text is
                # keyed under the Call-ID of the leg the message belongs to —
                # the event's ``call_id`` is exactly that leg's Call-ID (lld
                # §6.1 write path; cross-leg single-view correlation is a
                # registered gap, not silently assumed here).
                self._emit_trace_message(
                    direction=str(event.get("direction", "in")),
                    call_id=call_id,
                    method=str(event.get("method", "")),
                    payload=raw,
                )
            if name == "RESIP_RUNTIME_LEG_TERMINATED" and call_id:
                # See ADR-0031 / lld §6.2 (the leg-terminated fact event; E13
                # review F-2, closed by E19): this event is the production
                # trigger for the call-end trace mark and the controller
                # correlation drop. Idempotent by construction: the controller
                # correlation is pop-based (a duplicate, or the peer leg's own
                # event, is a no-op), the store's ``call_end_at`` is
                # first-writer-wins (lld §6.1), and the connection-closed hook
                # is guarded — a repeated event cannot double-count here.
                self.notify_leg_terminated(call_id)
        except Exception:
            # A broken consumer must not propagate into the DUM callback; the
            # record is lost and the failure is visible in the process log.
            logging.exception("native event callback dispatch failed")

    def _emit_nf13_record(
        self,
        event: str,
        fields: dict[str, str],
        *,
        call_id: str | None,
        direction: str | None,
        method: str | None,
        level: str,
    ) -> None:
        """Emit one REQ-NF-13-shaped record for a structured native event (F-1)."""
        _emit_nf13_record(
            _nf13_record(
                event,
                fields,
                timestamp=self._received_at(),
                trace_id=None,
                call_id=call_id,
                direction=direction,
                method=method,
                level=level,
            )
        )

    def notify_outbound_response(
        self,
        outbound_call_id: str,
        *,
        status_code: int,
        is_final: bool,
        inbound_call_id: str | None = None,
    ) -> tuple[ControllerEffect, ...]:
        """Update controller state when the native bridge reports an outbound response."""
        inbound = LegId(call_id=inbound_call_id) if inbound_call_id is not None else None
        return self._call_controller.on_outbound_response(
            LegId(call_id=outbound_call_id),
            status_code=status_code,
            is_final=is_final,
            inbound=inbound,
        )

    def notify_leg_terminated(self, call_id: str) -> tuple[ControllerEffect, ...]:
        """Drop controller correlation when DUM reports a leg terminated."""
        if self._on_connection_closed is not None and self._last_connection_id is not None:
            self._on_connection_closed(self._last_connection_id)
            self._last_connection_id = None
        # The leg's termination is the call-end mark of the trace: the first
        # writer wins in the store, so a duplicate notice cannot move the
        # retention basis. Clock read here, at the wiring layer. lld §6.1.
        self._emit_trace_call_end(call_id)
        return self._call_controller.on_leg_terminated(LegId(call_id=call_id))

    def _emit_trace_message(
        self,
        *,
        direction: str,
        call_id: str,
        method: str,
        payload: str,
        at: float | None = None,
    ) -> None:
        """Hand one captured message to the trace sink; never raise into the callback.

        Args:
            direction: ``in`` for a received message, ``out`` for a sent one.
            call_id: The SIP Call-ID of the leg.
            method: The SIP method of the message.
            payload: The raw text available at this boundary.
            at: The capture timestamp; when omitted the wiring-layer clock is read
                here. ``_on_invite`` passes the single clock reading it already took
                for ``decide()`` so the trace and the decision share one value (LOW-4).
        """
        if self._trace_sink is None:
            return
        try:
            self._trace_sink.record_message(
                CallTraceRecord(
                    call_id=call_id,
                    direction=direction,
                    method=method,
                    at=at if at is not None else self._received_at(),
                    payload=payload,
                )
            )
        except Exception:
            # A broken sink must not turn into a SIP error; the record is lost.
            logging.exception("call trace message emission failed")

    def _emit_trace_call_end(self, call_id: str) -> None:
        """Hand one call-end mark to the trace sink; never raise into the callback.

        Args:
            call_id: The SIP Call-ID of the terminated leg.
        """
        if self._trace_sink is None:
            return
        try:
            self._trace_sink.record_call_end(call_id, self._received_at())
        except Exception:
            logging.exception("call trace call-end emission failed")

    @property
    def call_controller(self) -> CallController:
        """The listener's in-memory cross-leg controller."""
        return self._call_controller

    def start(self) -> None:
        """Start the native listener on ``127.0.0.1:0``."""
        if self._handle is not None:
            raise RuntimeError("ResipRuntimeListener is already started")

        extension = self._extension or load_resip_runtime_extension()
        if extension is None:
            raise RuntimeError(
                "platform resip_runtime extension not built; run make m2-platform-resip-build"
            )
        self._extension = extension

        overlap_hook = self._on_overlap_started or self._reload_certificates_on_overlap
        self._gate.attach_overlap_hook(overlap_hook)

        seam = self._gate.current_seam()
        transport_config = self._native_transport_config(seam)
        established = self._on_dialog_established
        terminated = self._on_dialog_terminated
        # See ADR-0031: the structured event callback is always wired — it is
        # the product event path (REQ-NF-13 records + outbound trace capture);
        # the native start() keeps accepting the 2-arg / 4-arg shapes for the
        # direct-extension callers.
        self._handle = extension.start(
            self._on_invite,
            transport_config,
            established,
            terminated,
            self._on_event,
        )
        self._port = int(extension.get_port(self._handle))
        get_tls_port = getattr(extension, "get_tls_port", None)
        if get_tls_port is not None:
            tls_port = int(get_tls_port(self._handle))
            self._tls_port = tls_port if tls_port > 0 else None
        get_tcp_port = getattr(extension, "get_tcp_port", None)
        if get_tcp_port is not None:
            tcp_port = int(get_tcp_port(self._handle))
            self._tcp_port = tcp_port if tcp_port > 0 else None

    def stop(self) -> None:
        """Stop and join the native worker."""
        if self._handle is None or self._extension is None:
            return
        self._extension.stop(self._handle)
        self._handle = None
        self._port = None
        self._tls_port = None
        self._tcp_port = None
