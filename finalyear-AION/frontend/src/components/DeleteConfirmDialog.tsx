/** Marker the confirm flow passes for an emergency help alert. */
export const EMERGENCY = "EMERGENCY_HELP_ALERT";

type Props = {
  itemPath: string;
  itemType: "file" | "folder";
  onConfirm: () => void;
  onCancel: () => void;
  loading?: boolean;
};

export default function DeleteConfirmDialog({
  itemPath,
  itemType,
  onConfirm,
  onCancel,
  loading = false
}: Props) {
  const fileName = itemPath.split("\\").pop() || itemPath.split("/").pop() || "item";

  if (itemPath === EMERGENCY) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm" role="alertdialog" aria-label="Emergency help">
        <div className="w-[30rem] max-w-[92vw] rounded-2xl border-2 border-danger bg-panel p-7 text-center shadow-xl">
          <p className="text-3xl font-bold text-danger">Send help alert?</p>
          <p className="mt-3 text-base text-slate-200">AION will send a WhatsApp message to your emergency contacts asking them to call or check on you now.</p>
          <p className="mt-2 text-sm text-slate-400">Say “yes” or “no”, or tap a button.</p>
          <div className="mt-6 grid grid-cols-2 gap-3">
            <button className="rounded-xl border border-line px-4 py-4 text-lg text-slate-200 hover:bg-panel2" onClick={onCancel} disabled={loading}>No, cancel</button>
            <button autoFocus className="rounded-xl bg-danger px-4 py-4 text-lg font-bold text-[#ffffff] hover:brightness-110" onClick={onConfirm} disabled={loading}>
              {loading ? "Sending…" : "Yes, send help"}
            </button>
          </div>
        </div>
      </div>
    );
  }

  // A message to a real person: show who and the exact words; it cannot be undone.
  const whatsapp = /^WhatsApp message to (.+?): “([\s\S]*)”$/.exec(itemPath);
  if (whatsapp) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm">
        <div className="w-96 max-w-[90vw] rounded-xl border border-line bg-panel p-6 shadow-xl">
          <h2 className="text-base font-semibold text-white">Send this WhatsApp message?</h2>
          <p className="mt-4 text-xs uppercase tracking-widest text-slate-400">To</p>
          <p className="text-base text-slate-100">{whatsapp[1]}</p>
          <p className="mt-3 text-xs uppercase tracking-widest text-slate-400">Message</p>
          <p className="rounded-lg bg-panel2 p-3 text-base text-slate-100">{whatsapp[2]}</p>
          <p className="mt-3 text-xs text-slate-400">A sent message can't be undone. You can also say “yes” or “no”.</p>
          <div className="mt-5 flex justify-end gap-3">
            <button className="rounded-lg border border-line px-4 py-2 text-sm text-slate-300 hover:bg-panel2" onClick={onCancel}
              disabled={loading}>Cancel</button>
            <button className="rounded-lg bg-neon px-4 py-2 text-sm font-semibold text-[#0b0f19] hover:brightness-110" onClick={onConfirm}
              disabled={loading}>{loading ? "Sending…" : "Send"}</button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm">
      <div className="w-96 max-w-[90vw] rounded-xl border border-danger bg-panel shadow-xl">
        {/* Header */}
        <div className="border-b border-danger bg-gradient-to-r from-[#2a1416] via-[#3b1519] to-[#2a1416] px-6 py-4 rounded-t-xl">
          <h2 className="text-sm font-semibold text-danger uppercase tracking-wider">Confirm High-Risk Action</h2>
        </div>

        {/* Content */}
        <div className="p-6 space-y-4">
          {/* Warning */}
          <div className="bg-danger/10 border border-danger/30 rounded-lg p-4">
            <p className="text-sm text-danger font-semibold mb-1">High-risk action</p>
            <p className="text-xs text-slate-300 leading-relaxed">
              Items are moved to the Windows Recycle Bin (not erased), and AION can restore them with Undo.
            </p>
          </div>

          {/* Item Details */}
          <div className="bg-panel2 rounded-lg p-4 border border-line">
            <p className="text-xs uppercase tracking-widest text-slate-400 mb-2">Affected item</p>
            <p className="text-sm font-mono text-slate-200 break-all line-clamp-2">{itemPath}</p>
            <p className="text-xs text-slate-400 mt-2 capitalize">{itemType}</p>
          </div>

          {/* Additional Warning */}
          <div className="bg-yellow-500/10 border border-yellow-500/30 rounded-lg p-4">
            <p className="text-xs text-yellow-200 leading-relaxed">
              Make sure you want to remove <span className="font-semibold">"{fileName}"</span> before confirming.
            </p>
          </div>
        </div>

        {/* Buttons */}
        <div className="border-t border-line bg-panel2 px-6 py-4 rounded-b-xl flex gap-3 justify-end">
          <button
            className="px-4 py-2 rounded-lg border border-line text-slate-300 text-xs font-semibold hover:bg-panel disabled:opacity-60"
            onClick={onCancel}
            disabled={loading}
          >
            Cancel
          </button>
          <button
            className="px-4 py-2 rounded-lg bg-danger text-[#ffffff] text-xs font-semibold hover:bg-danger/90 disabled:opacity-60"
            onClick={onConfirm}
            disabled={loading}
          >
            {loading ? "Working..." : "Yes, continue"}
          </button>
        </div>
      </div>
    </div>
  );
}
