import React, { useCallback, useEffect, useState } from 'react';
import { AdminReferralBalance, adminApi } from '../../lib/adminApi';
import { Btn, Card, errMsg, inputCls } from './ui';

// Referral balances are kept apart from users' withdrawable balances. The admin pays them out on the user's
// behalf by the medium the user deposited with (M-Pesa to their phone, crypto to their wallet), then records it here.
export const AdminReferralPayouts: React.FC<{ notify: (msg: string, error?: boolean) => void }> = ({ notify }) => {
  const [rows, setRows] = useState<AdminReferralBalance[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [form, setForm] = useState({ amount: '', reference: '' });
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    adminApi.referralBalances().then(setRows).catch((e) => notify(errMsg(e), true));
  }, [notify]);
  useEffect(load, [load]);

  const pay = async (r: AdminReferralBalance) => {
    const amount = Number(form.amount);
    if (!(amount > 0) || amount > Number(r.balance)) {
      notify(`Enter an amount between 0.01 and ${r.balance}.`, true);
      return;
    }
    setBusy(true);
    try {
      await adminApi.payReferral({ user_id: r.user_id, amount: amount.toFixed(2), reference: form.reference.trim() || null });
      notify(`Recorded a $${amount.toFixed(2)} referral payout for ${r.username}.`);
      setOpen(null);
      setForm({ amount: '', reference: '' });
      load();
    } catch (e) {
      notify(errMsg(e), true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Referral balances to pay out">
      {rows.length === 0 ? (
        <p className="text-xs text-[#71789c]">No user has a referral balance right now.</p>
      ) : (
        <div className="space-y-3">
          {rows.map((r) => (
            <div key={r.user_id} className="rounded-xl bg-[#0b0c16] border border-[#1e203b] p-3 text-xs space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-bold text-white">{r.username}</span> <span className="text-[#71789c]">{r.email}</span>
                </div>
                <span className="font-mono font-bold text-sky-400">${Number(r.balance).toFixed(2)}</span>
              </div>
              <div className="text-[#a0a6c7]">
                Pay via <strong className="text-white">{r.medium ?? 'unknown (no confirmed deposit)'}</strong>
                {r.destination ? <> to <span className="font-mono text-emerald-300">{r.destination}</span></> : r.medium ? ' (ask the user for a wallet address)' : ''}
                {r.kes_equivalent && <> · about <strong className="text-white">KES {Number(r.kes_equivalent).toLocaleString()}</strong></>}
              </div>
              {open === r.user_id ? (
                <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 items-end">
                  <input className={inputCls} type="number" min="0.01" step="0.01" placeholder={`Amount (max ${r.balance})`} value={form.amount} onChange={(e) => setForm((f) => ({ ...f, amount: e.target.value }))} />
                  <input className={`${inputCls} sm:col-span-2`} placeholder="M-Pesa code or transaction hash you sent" value={form.reference} onChange={(e) => setForm((f) => ({ ...f, reference: e.target.value }))} />
                  <Btn variant="primary" disabled={busy} onClick={() => pay(r)}>{busy ? 'Saving…' : 'Mark as paid'}</Btn>
                </div>
              ) : (
                <Btn onClick={() => { setOpen(r.user_id); setForm({ amount: r.balance, reference: '' }); }}>Record a payout</Btn>
              )}
            </div>
          ))}
        </div>
      )}
      <p className="text-[11px] text-[#71789c] mt-3">
        Send the money yourself first, then record it here. That reduces the user's referral balance by the amount paid.
      </p>
    </Card>
  );
};
