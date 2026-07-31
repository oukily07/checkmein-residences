"use client";

import { useEffect, useRef } from "react";
import { createClient } from "@/lib/supabase";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export interface CheckinCompletedPayload {
  type: "checkin_completed";
  checkin_id: string;
  room_id: string;
  room_number?: string | null;
  guest_name?: string | null;
}

const RECONNECT_DELAY_MS = 5000;

/** Converts the HTTP API base URL into the corresponding WebSocket URL. */
function wsBaseUrl(): string {
  const base = API_URL.replace(/^http/, "ws").replace(/\/+$/, "");
  return `${base}/checkins/ws`;
}

/**
 * Live reception socket. Connects to the backend's `GET /checkins/ws/{residence_id}?token=…`
 * endpoint using the staff's Supabase access token, and invokes `onCheckinCompleted`
 * whenever a guest finishes their check-in for that residence.
 *
 * Reconnects automatically (with the reconnect-delay) if the connection drops.
 * Pass `residenceId === null` to keep the socket closed (e.g. before the staff
 * profile is loaded).
 */
export function useReceptionSocket(
  residenceId: string | null,
  onCheckinCompleted: (payload: CheckinCompletedPayload) => void,
): void {
  const handlerRef = useRef(onCheckinCompleted);
  handlerRef.current = onCheckinCompleted;

  useEffect(() => {
    if (!residenceId) return;

    let ws: WebSocket | null = null;
    let closedByCleanup = false;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;

    const connect = async () => {
      try {
        const supabase = createClient();
        const { data } = await supabase.auth.getSession();
        // Cleanup ran while we awaited the session — don't open a socket now.
        if (closedByCleanup) return;
        const token = data.session?.access_token;
        if (!token) {
          // not logged in — retry after the delay
          retryTimer = setTimeout(connect, RECONNECT_DELAY_MS);
          return;
        }

        ws = new WebSocket(`${wsBaseUrl()}/${residenceId}?token=${encodeURIComponent(token)}`);

        ws.onmessage = (event) => {
          try {
            const message = JSON.parse(event.data as string);
            if (message?.type === "checkin_completed") {
              handlerRef.current(message as CheckinCompletedPayload);
            }
          } catch {
            // malformed payload — ignore
          }
        };

        ws.onclose = () => {
          if (!closedByCleanup) {
            retryTimer = setTimeout(connect, RECONNECT_DELAY_MS);
          }
        };
      } catch {
        // session fetch failed — retry after the delay
        retryTimer = setTimeout(connect, RECONNECT_DELAY_MS);
      }
    };

    connect();

    return () => {
      closedByCleanup = true;
      if (retryTimer) clearTimeout(retryTimer);
      ws?.close();
    };
  }, [residenceId]);
}
