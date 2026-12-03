import { useEffect, useRef, useState } from "react";
import { api, UnauthorizedError } from "../api/client";
import type { AlertItem, TelemetryPacket, WsConnectionState } from "../types";

interface UseTelemetrySocketOptions {
  enabled: boolean;
  onTelemetry: (pkt: TelemetryPacket) => void;
  onAlert: (alert: AlertItem) => void;
  onPollFallback: () => Promise<void>;
}

const MAX_BACKOFF_MS = 30_000;
const HEARTBEAT_MS = 20_000;
const POLL_INTERVAL_MS = 5_000;

export function useTelemetrySocket({
  enabled,
  onTelemetry,
  onAlert,
  onPollFallback,
}: UseTelemetrySocketOptions): WsConnectionState {
  const [status, setStatus] = useState<WsConnectionState>("RECONNECTING");

  const onTelemetryRef = useRef(onTelemetry);
  const onAlertRef = useRef(onAlert);
  const onPollRef = useRef(onPollFallback);

  useEffect(() => {
    onTelemetryRef.current = onTelemetry;
    onAlertRef.current = onAlert;
    onPollRef.current = onPollFallback;
  }, [onTelemetry, onAlert, onPollFallback]);

  useEffect(() => {
    if (!enabled) {
      setStatus("POLLING_FALLBACK");
      return;
    }

    let cancelled = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let heartbeatTimer: number | null = null;
    let attempt = 0;

    const clearTimers = () => {
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
      if (heartbeatTimer !== null) {
        window.clearInterval(heartbeatTimer);
        heartbeatTimer = null;
      }
    };

    const scheduleReconnect = () => {
      if (cancelled) return;
      attempt += 1;
      const delay = Math.min(MAX_BACKOFF_MS, 1000 * 2 ** Math.min(attempt - 1, 5));
      setStatus(attempt >= 3 ? "POLLING_FALLBACK" : "RECONNECTING");
      reconnectTimer = window.setTimeout(() => {
        void connect();
      }, delay);
    };

    const connect = async () => {
      if (cancelled) return;
      setStatus(attempt >= 3 ? "POLLING_FALLBACK" : "RECONNECTING");
      try {
        const { ticket } = await api.createWsTicket();
        if (cancelled) return;
        const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
        const wsUrl = `${proto}//${window.location.host}/ws/telemetry?ticket=${encodeURIComponent(ticket)}`;
        ws = new WebSocket(wsUrl);

        ws.onopen = () => {
          if (cancelled) return;
          attempt = 0;
          setStatus("LIVE_WS");
          heartbeatTimer = window.setInterval(() => {
            if (ws && ws.readyState === WebSocket.OPEN) {
              ws.send("ping");
            }
          }, HEARTBEAT_MS);
        };

        ws.onmessage = (evt) => {
          if (evt.data === "pong") return;
          try {
            const msg = JSON.parse(evt.data);
            if (msg.type === "telemetry") {
              onTelemetryRef.current(msg.data as TelemetryPacket);
            } else if (msg.type === "alert") {
              onAlertRef.current(msg.data as AlertItem);
            }
          } catch {
            // ignore malformed frames
          }
        };

        ws.onerror = () => {
          ws?.close();
        };

        ws.onclose = () => {
          if (heartbeatTimer !== null) {
            window.clearInterval(heartbeatTimer);
            heartbeatTimer = null;
          }
          if (!cancelled) {
            scheduleReconnect();
          }
        };
      } catch (err) {
        if (err instanceof UnauthorizedError) {
          cancelled = true;
          clearTimers();
          window.clearInterval(pollTimer);
          return;
        }
        scheduleReconnect();
      }
    };

    const pollTimer = window.setInterval(() => {
      if (cancelled) return;
      if (!ws || ws.readyState !== WebSocket.OPEN) {
        onPollRef.current().catch((err) => {
          if (err instanceof UnauthorizedError) {
            cancelled = true;
            clearTimers();
            window.clearInterval(pollTimer);
            ws?.close();
          }
        });
      }
    }, POLL_INTERVAL_MS);

    void connect();

    return () => {
      cancelled = true;
      clearTimers();
      window.clearInterval(pollTimer);
      ws?.close();
    };
  }, [enabled]);

  return status;
}
