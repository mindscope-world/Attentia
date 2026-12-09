import React, { useEffect, useState } from 'react';
import { FlaskConical, RotateCcw } from 'lucide-react';
import { ApiSandbox, sandboxApi, tokenStore } from '../../lib/api';

// Test-account tool: every package has its own wallet (balance, ads, activity). Switch between them,
// or reset everything and start over. The server only exposes this to the test account.
export const SandboxSwitcher: React.FC = () => {
  const [box, setBox] = useState<ApiSandbox | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    sandboxApi.get().then(setBox).catch(() => setBox(null));
  }, []);
  if (!box?.enabled) return null;

  const active = box.slots.find((s) => s.active);

  const apply = async (call: () => Promise<{ access_token: string }>) => {
    setBusy(true);
    try {
      const res = await call();
      tokenStore.set(res.access_token);
      window.location.reload(); // reload so every page loads the other wallet's data
    } catch {
      setBusy(false);
    }
  };

  const reset = () => {
    if (window.confirm('Reset the test account? All balances, ads, activity and packages are wiped and you start over on the free trial.')) {
      void apply(() => sandboxApi.reset());
    }
  };

  return (
    <div className="relative">
      <button
        onClick={() => setOpen(!open)}
        className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-amber-950/40 border border-amber-700/50 text-amber-300 text-xs font-bold cursor-pointer"
        title="Test account: switch package wallet"
      >
        <FlaskConical className="w-3.5 h-3.5" />
        <span>{active?.name ?? 'Test'}</span>
      </button>
      {open && (
        <div className="absolute right-0 mt-2 w-72 rounded-2xl bg-[#121326] border border-[#2b2e55] shadow-2xl p-3 z-50 space-y-2">
          <p className="text-[11px] text-[#8a91b4] px-1">Test mode: each package keeps its own balance and activity.</p>
          {box.slots.map((s) => (
            <button
              key={s.slot}
              disabled={busy || s.active}
              onClick={() => void apply(() => sandboxApi.switchTo(s.slot))}
              className={`w-full flex items-center justify-between px-3 py-2 rounded-xl border text-xs text-left cursor-pointer ${
                s.active ? 'bg-[#251f50] border-[#7d5efc] text-white' : 'bg-[#0e0f1e] border-[#1f223d] text-[#a0a6c7] hover:text-white'
              }`}
            >
              <span className="font-bold">{s.name}</span>
              <span className="font-mono">
                ${Number(s.balance).toFixed(2)} · {s.ads} ads
              </span>
            </button>
          ))}
          <button
            disabled={busy}
            onClick={reset}
            className="w-full flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl bg-rose-950/40 border border-rose-800/50 text-rose-300 text-xs font-bold cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Reset everything and start over</span>
          </button>
        </div>
      )}
    </div>
  );
};
