import type { ButtonHTMLAttributes, HTMLAttributes, ReactNode } from "react";
import { cn } from "../lib/cn";

export function Button({
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      className={cn(
        "inline-flex min-h-10 items-center justify-center gap-2 rounded-md bg-[#5965f3] px-4 py-2 text-sm font-semibold text-white hover:bg-[#4d58df] disabled:cursor-not-allowed disabled:opacity-50",
        className,
      )}
      {...props}
    />
  );
}

export function Panel({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-[10px] bg-[#0d1221] p-5 ring-1 ring-[#202941]",
        className,
      )}
      {...props}
    />
  );
}

export function Badge({
  children,
  tone = "stone",
}: {
  children: ReactNode;
  tone?: "stone" | "orange" | "green";
}) {
  const tones = {
    stone: "bg-[#161d30] text-[#aab3c7] ring-[#29334c]",
    orange: "bg-[#302416] text-[#f6b85e] ring-[#5a3d1d]",
    green: "bg-[#0d2922] text-[#75dfb1] ring-[#255243]",
  };
  return (
    <span
      className={cn(
        "inline-flex rounded-full px-2.5 py-1 text-xs font-semibold ring-1",
        tones[tone],
      )}
    >
      {children}
    </span>
  );
}

export function SectionTitle({
  kicker,
  title,
  detail,
}: {
  kicker: string;
  title: string;
  detail: string;
}) {
  return (
    <header className="mb-5 max-w-3xl">
      <p className="mb-2 text-xs font-medium text-[#7a84ff]">{kicker}</p>
      <h2 className="text-xl font-semibold text-balance text-white">{title}</h2>
      <p className="mt-2 text-sm leading-6 text-pretty text-[#778198]">
        {detail}
      </p>
    </header>
  );
}

export function ErrorNote({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p
      role="alert"
      className="mb-4 rounded-md border border-[#633044] bg-[#2d111d] p-3 text-sm text-[#ff91aa]"
    >
      {message}
    </p>
  );
}

export function EmptyState({
  title,
  detail,
  action,
}: {
  title: string;
  detail: string;
  action?: ReactNode;
}) {
  return (
    <div className="m-1 rounded-[10px] border border-dashed border-[#29334c] bg-[#090d19] p-8 text-center">
      <h3 className="text-lg font-semibold text-balance text-white">{title}</h3>
      <p className="mx-auto mt-2 max-w-md text-sm text-pretty text-[#778198]">
        {detail}
      </p>
      {action ? <div className="mt-5">{action}</div> : null}
    </div>
  );
}

export function SkeletonRows() {
  return (
    <div aria-label="正在加载" className="space-y-3">
      {[1, 2, 3].map((item) => (
        <div key={item} className="h-16 rounded-md bg-[#11182a]" />
      ))}
    </div>
  );
}
