import type { ReactNode } from "react";
import { PackageOpen } from "lucide-react";
import "../styles/commerce.css";

const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 0, maximumFractionDigits: 2 });
export const money = (amount: number) => inr.format(amount);
export const statusLabel = (status: string) => status.toLowerCase().replaceAll("_", " ").replace(/^./, letter => letter.toUpperCase());

export function StatusBadge({ status }: { status: string }) {
  return <span className="commerce-badge" data-status={status}><span aria-hidden="true" />{statusLabel(status)}</span>;
}

export function CommerceNotice({ title, children, error = false }: { title: string; children?: ReactNode; error?: boolean }) {
  return <div className="commerce-notice" role={error ? "alert" : undefined}>
    <PackageOpen size={24} aria-hidden="true" />
    <h2>{title}</h2>
    {children}
  </div>;
}

export function CommerceLoading({ label }: { label: string }) {
  return <div className="commerce-loading" role="status">
    <span className="sr-only">{label}</span>
    <div aria-hidden="true"><i /><i /><i /></div>
  </div>;
}
