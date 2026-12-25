import { useEffect, useId, useRef, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Problem } from "./feedback";

/** Open for as long as it is rendered. */
export function Dialog(props: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const title = useId();
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={title}
      onCancel={(event) => {
        event.preventDefault();
        props.onClose();
      }}
      className="m-auto max-h-[92dvh] w-[min(34rem,calc(100vw-1.5rem))] overflow-y-auto rounded-2xl border border-line bg-card p-5 text-ink sm:p-6"
    >
      <h2 id={title} className="mb-4">
        {props.title}
      </h2>
      {props.children}
    </dialog>
  );
}

/**
 * The buttons at the foot of a dialog: an optional destructive action on the left, then Cancel and
 * the main action (passed as children) on the right.
 */
export function DialogActions(props: { onCancel: () => void; cancelLabel?: string; danger?: ReactNode; children: ReactNode }) {
  const { t } = useTranslation();
  const { onCancel, danger, children } = props;
  return (
    <div className="flex flex-wrap justify-end gap-2">
      {danger && <span className="mr-auto">{danger}</span>}
      <button type="button" className="btn" onClick={onCancel}>
        {props.cancelLabel ?? t("common.cancel")}
      </button>
      {children}
    </div>
  );
}

/** Asks before something that cannot be undone. The confirm button says what will happen. */
export function ConfirmDialog(props: {
  title: string;
  action: string;
  children: ReactNode;
  pending: boolean;
  error: Error | null;
  onConfirm: () => void;
  onClose: () => void;
}) {
  return (
    <Dialog title={props.title} onClose={props.onClose}>
      <div className="space-y-4">
        {props.children}
        <Problem error={props.error} />
        <DialogActions onCancel={props.onClose}>
          <button type="button" className="btn btn-danger" disabled={props.pending} onClick={props.onConfirm}>
            {props.action}
          </button>
        </DialogActions>
      </div>
    </Dialog>
  );
}
