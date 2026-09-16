import { AlertDialog } from "@base-ui/react/alert-dialog";
import type { ReactElement, ReactNode } from "react";
import { Button } from "./ui";

export function ConfirmDialog({
  trigger,
  title,
  detail,
  confirmLabel,
  onConfirm,
}: {
  trigger: ReactNode;
  title: string;
  detail: string;
  confirmLabel: string;
  onConfirm: () => void;
}) {
  return (
    <AlertDialog.Root>
      <AlertDialog.Trigger render={trigger as ReactElement} />
      <AlertDialog.Portal>
        <AlertDialog.Backdrop className="fixed inset-0 z-40 bg-[#02040b]/80" />
        <AlertDialog.Popup className="fixed top-1/2 left-1/2 z-50 w-[min(92vw,30rem)] -translate-x-1/2 -translate-y-1/2 rounded-[10px] bg-[#0d1221] p-6 text-slate-100 shadow-xl ring-1 ring-[#29345a]">
          <AlertDialog.Title className="text-xl font-semibold text-balance text-white">
            {title}
          </AlertDialog.Title>
          <AlertDialog.Description className="mt-3 text-sm leading-6 text-pretty text-[#9aa4ba]">
            {detail}
          </AlertDialog.Description>
          <div className="mt-6 flex justify-end gap-3">
            <AlertDialog.Close
              render={
                <Button className="bg-[#151c32] text-[#b8c0d4] hover:bg-[#1c2540]" />
              }
            >
              取消
            </AlertDialog.Close>
            <AlertDialog.Close
              render={
                <Button
                  className="bg-[#d94464] hover:bg-[#c63757]"
                  onClick={onConfirm}
                />
              }
            >
              {confirmLabel}
            </AlertDialog.Close>
          </div>
        </AlertDialog.Popup>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
