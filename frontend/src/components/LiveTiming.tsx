import { useEffect, useState } from "react";
import type { components } from "../types/types.gen";
import { statusLabel } from "./CommerceUI";

type Order = components["schemas"]["OrderView"];
type Availability = components["schemas"]["RestaurantAvailability"];

export function pollWhileVisible(refresh: () => Promise<void>, interval: number) {
  let running = false;
  const tick = async () => {
    if (running || document.visibilityState === "hidden") return;
    running = true;
    try { await refresh(); } finally { running = false; }
  };
  void tick();
  const timer = window.setInterval(() => void tick(), interval);
  const visible = () => { void tick(); };
  document.addEventListener("visibilitychange", visible);
  return () => {
    window.clearInterval(timer);
    document.removeEventListener("visibilitychange", visible);
  };
}

export function OrderTiming({ order }: { order: Order }) {
  const [elapsed, setElapsed] = useState(0);
  const active = order.status !== "DELIVERED" && order.status !== "CANCELLED";
  useEffect(() => {
    setElapsed(0);
    if (!active || !order.server_now) return;
    const anchor = performance.now();
    const timer = window.setInterval(() => setElapsed(performance.now() - anchor), 1000);
    return () => window.clearInterval(timer);
  }, [active, order.server_now]);
  if (!active || !order.estimated_delivery_at || !order.server_now) return null;
  const now = Date.parse(order.server_now) + elapsed;
  const seconds = (deadline: string) => Math.max(0, Math.ceil((Date.parse(deadline) - now) / 1000));
  const format = (value: number) => {
    const minutes = Math.floor(value / 60);
    return minutes ? `${minutes}m ${value % 60}s` : `${value}s`;
  };
  const remaining = seconds(order.estimated_delivery_at);
  const next = order.next_status_at ? seconds(order.next_status_at) : null;
  return <div className="order-timing">
    <p>{remaining ? `Arrival in ${format(remaining)}` : "Checking delivery status…"}
      {" · "}<time dateTime={order.estimated_delivery_at}>
        {new Date(order.estimated_delivery_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}
      </time></p>
    {order.next_status && next != null && next > 0 && order.next_status !== "DELIVERED" &&
      <small>{statusLabel(order.next_status)} in {format(next)}</small>}
    {order.simulation.time_scale > 1 && <small>{order.simulation.note}</small>}
  </div>;
}

const openingTime = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata", weekday: "short", hour: "numeric", minute: "2-digit",
});

export function RestaurantStatus({ availability }: { availability: Availability }) {
  return <div className="restaurant-availability">
    <span className={availability.is_open ? "restaurant-open" : "restaurant-closed"}>
      {availability.is_open ? "Open" : "Closed"}
    </span>
    {!availability.is_open && <small>
      {availability.open_hours} IST
      {availability.next_opening_at && ` · Opens ${openingTime.format(new Date(availability.next_opening_at))} IST`}
    </small>}
  </div>;
}
