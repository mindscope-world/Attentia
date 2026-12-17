import React, { useCallback, useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { AdminDeposit, AdminUser, AdminWithdrawal, adminApi } from '../../lib/adminApi';
import { ApiMpesaInfo } from '../../lib/api';
import { AdminReferralPayouts } from './AdminReferralPayouts';
import { Badge, Btn, Card, Field, Table, errMsg, fmtDate, fmtMoney, inputCls } from './ui';

export const AdminFunds: React.FC<{ notify: (msg: string, error?: boolean) => void }> = ({ notify }) => {
  const [filter, setFilter] = useState<'requested' | 'completed' | 'rejected' | ''>('requested');
  const [withdrawals, setWithdrawals] = useState<AdminWithdrawal[]>([]);
  const [deposits, setDeposits] = useState<AdminDeposit[]>([]);
  const [names, setNames] = useState<Record<string, string>>({});
  const [users, setUsers] = useState<Record<string, AdminUser>>({});
  const [mpesa, setMpesa] = useState<ApiMpesaInfo | null>(null);
  const [numForm, setNumForm] = useState({ phone: '', name: '' });
  const [savingNum, setSavingNum] = useState(false);
  const [detail, setDetail] = useState<{ kind: 'withdrawal' | 'deposit'; id: string } | null>(null);
  const [action, setAction] = useState<{ id: string; kind: 'approve' | 'reject' } | null>(null);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    Promise.all([adminApi.withdrawals(filter || undefined), adminApi.deposits(), adminApi.users()])
      .then(([w, d, u]) => {
        setWithdrawals(w);
        setDeposits(d);
        setNames(Object.fromEntries(u.map((x: AdminUser) => [x.id, x.username])));
        setUsers(Object.fromEntries(u.map((x: AdminUser) => [x.id, x])));
      })
      .catch((e) => notify(errMsg(e), true));
  }, [filter]);

  useEffect(load, [load]);

  // Deposit number + live KES/USD rate (refreshed with the rest of the page).
  const loadMpesa = useCallback(() => {
    adminApi
      .mpesaSettings()
      .then((m) => {
        setMpesa(m);
        setNumForm((f) => (f.phone || f.name ? f : { phone: m.phone, name: m.account_name }));
      })
      .catch(() => undefined);
  }, []);
  useEffect(loadMpesa, [loadMpesa]);
  useEffect(() => {
    const t = setInterval(loadMpesa, 60000);
    return () => clearInterval(t);
  }, [loadMpesa]);

  const rate = mpesa ? Number(mpesa.kes_per_usd) : 0;
  const kes = (usd: string | number | null | undefined) =>
    rate ? `KES ${Math.round(Number(usd ?? 0) * rate).toLocaleString()}` : '';
  const withKes = (usd: string | number | null | undefined, network: string) =>
    network === 'MPESA' && rate ? `${fmtMoney(usd)} · ${kes(usd)}` : fmtMoney(usd);

  const saveNumber = async () => {
    setSavingNum(true);
    try {
      const m = await adminApi.saveMpesaSettings(numForm.phone.trim(), numForm.name.trim());
      setMpesa(m);
      setNumForm({ phone: m.phone, name: m.account_name });
      notify('Deposit number updated. Participants see it immediately.');
    } catch (e) {
      notify(errMsg(e), true);
    } finally {
      setSavingNum(false);
    }
  };
  useEffect(() => {
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [load]);

  const who = (id: string) => names[id] ?? id.slice(0, 8);
  const phoneOf = (id: string) => (users[id]?.phone ? `+${users[id].phone}` : '');
  const openDetail = (kind: 'withdrawal' | 'deposit', id: string) => {
    setDetail({ kind, id });
    setAction(null);
    setText('');
  };
  const closeDetail = () => {
    setDetail(null);
    setAction(null);
    setText('');
    setCustomKes('');
  };
  const userLabel = (id: string) => {
    const u = users[id];
    return u ? `${u.username} · ${u.email}${u.phone ? ` · +${u.phone}` : ''}` : id;
  };
  const selWithdrawal = detail?.kind === 'withdrawal' ? withdrawals.find((w) => w.id === detail.id) : undefined;
  const selDeposit = detail?.kind === 'deposit' ? deposits.find((d) => d.id === detail.id) : undefined;

  const submit = async () => {
    if (!action) return;
    setBusy(true);
    try {
      if (action.kind === 'approve') await adminApi.approveWithdrawal(action.id, text.trim());
      else await adminApi.rejectWithdrawal(action.id, text.trim());
      notify(action.kind === 'approve' ? 'Withdrawal approved.' : 'Withdrawal rejected and funds returned.');
      closeDetail();
      load();
    } catch (e) {
      notify(errMsg(e), true);
    } finally {
      setBusy(false);
    }
  };

  const mpesaAction = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try {
      await fn();
      notify(ok);
      closeDetail();
      load();
    } catch (e) {
      notify(errMsg(e), true);
    } finally {
      setBusy(false);
    }
  };
  // One click: confirm the amount the participant was asked to send. If they sent a different
  // amount, open the deposit and type the KES actually received instead.
  const expectedKes = (d: AdminDeposit) => (rate ? String(Math.round(Number(d.expected_amount) * rate)) : '');
  const confirmMpesa = (d: AdminDeposit, kesAmount: string = expectedKes(d)) => {
    if (!(Number(kesAmount) > 0)) {
      notify('The KES rate is unavailable; type the amount received in the deposit details.', true);
      return;
    }
    void mpesaAction(() => adminApi.confirmMpesaDeposit(d.id, kesAmount), `Confirmed KES ${Number(kesAmount).toLocaleString()} from ${who(d.user_id)}.`);
  };
  const [customKes, setCustomKes] = useState('');
  const rejectMpesa = (d: AdminDeposit) => {
    if (window.confirm(`Reject this M-Pesa payment${d.tx_hash ? ` (${d.tx_hash})` : ''}?`)) void mpesaAction(() => adminApi.rejectMpesaDeposit(d.id), 'Deposit rejected.');
  };

  const tone = (s: string) => (s === 'completed' || s === 'confirmed' ? 'green' : s === 'rejected' || s === 'failed' || s === 'expired' ? 'red' : 'amber');

  return (
    <div className="space-y-5">
      <AdminReferralPayouts notify={notify} />
      <Card
        title="M-Pesa deposit number"
        action={
          mpesa && (
            <span className="text-[10px] font-mono text-[#71789c]">
              1 USD = KES {Number(mpesa.kes_per_usd).toFixed(2)} ·{' '}
              {mpesa.rate_source === 'live' ? 'live rate' : 'offline: using configured rate'}
            </span>
          )
        }
      >
        <div className="grid sm:grid-cols-[1fr_1fr_auto] gap-3 items-end">
          <Field label="Pochi La Biashara number participants pay">
            <input
              className={inputCls}
              inputMode="tel"
              placeholder="e.g. 0712 345 678"
              value={numForm.phone}
              onChange={(e) => setNumForm({ ...numForm, phone: e.target.value })}
            />
          </Field>
          <Field label="Account name shown to them">
            <input className={inputCls} placeholder="Rewardly Ltd" value={numForm.name} onChange={(e) => setNumForm({ ...numForm, name: e.target.value })} />
          </Field>
          <Btn
            variant="primary"
            disabled={savingNum || !mpesa || (numForm.phone.trim() === mpesa.phone && numForm.name.trim() === mpesa.account_name) || numForm.name.trim().length < 2}
            onClick={saveNumber}
          >
            {savingNum ? 'Saving…' : 'Save number'}
          </Btn>
        </div>
        <p className="text-[10px] text-[#71789c] mt-2">
          This is the number shown on every participant's deposit page. Amounts are converted to KES at the live rate; check the received KES before confirming a payment.
        </p>
      </Card>

      <Card
        title="Withdrawals"
        action={
          <select className={`${inputCls} !w-auto`} value={filter} onChange={(e) => setFilter(e.target.value as typeof filter)}>
            <option value="requested">Awaiting review</option>
            <option value="completed">Completed</option>
            <option value="rejected">Rejected</option>
            <option value="">All</option>
          </select>
        }
      >
        <Table head={['User', 'Amount', 'Net', 'Destination', 'Status', 'Requested', '']} isEmpty={withdrawals.length === 0} empty="No withdrawals.">
          {withdrawals.map((w) => (
            <React.Fragment key={w.id}>
              <tr onClick={() => openDetail('withdrawal', w.id)} className="cursor-pointer hover:bg-[#151832]">
                <td className="py-2.5 pr-4 font-semibold text-white">{who(w.user_id)}<span className="block font-mono font-normal text-[10px] text-[#71789c]">{phoneOf(w.user_id)}</span></td>
                <td className="pr-4 font-mono">{fmtMoney(w.amount)}</td>
                <td className="pr-4 font-mono">{withKes(w.net_amount, w.network)}</td>
                <td className="pr-4 font-mono">
                  <span className="text-[#71789c]">{w.network}</span>{' '}
                  {w.network === 'MPESA' ? `+${w.address}` : `${w.address.slice(0, 10)}…${w.address.slice(-6)}`}
                </td>
                <td className="pr-4">
                  <Badge tone={tone(w.status)}>{w.status}</Badge>
                </td>
                <td className="pr-4 whitespace-nowrap">{fmtDate(w.created_at)}</td>
                <td className="text-right whitespace-nowrap">
                  {w.status === 'requested' && (
                    <div className="flex gap-2 justify-end" onClick={(e) => e.stopPropagation()}>
                      <Btn variant="primary" onClick={() => { openDetail('withdrawal', w.id); setAction({ id: w.id, kind: 'approve' }); }}>
                        Approve
                      </Btn>
                      <Btn variant="danger" onClick={() => { openDetail('withdrawal', w.id); setAction({ id: w.id, kind: 'reject' }); }}>
                        Reject
                      </Btn>
                    </div>
                  )}
                </td>
              </tr>
            </React.Fragment>
          ))}
        </Table>
      </Card>

      <Card title="Deposits">
        <Table head={['User', 'Network', 'Expected', 'Received', 'Status', 'Created', '']} isEmpty={deposits.length === 0} empty="No deposits.">
          {deposits.map((d) => (
            <tr key={d.id} onClick={() => openDetail('deposit', d.id)} className="cursor-pointer hover:bg-[#151832]">
              <td className="py-2.5 pr-4 font-semibold text-white">{who(d.user_id)}<span className="block font-mono font-normal text-[10px] text-[#71789c]">{phoneOf(d.user_id)}</span></td>
              <td className="pr-4">
                {d.network} <span className="text-[#71789c]">{d.asset}</span>
              </td>
              <td className="pr-4 font-mono">{withKes(d.expected_amount, d.network)}</td>
              <td className="pr-4 font-mono">{d.received_amount ? withKes(d.received_amount, d.network) : '—'}</td>
              <td className="pr-4">
                <Badge tone={tone(d.status)}>{d.status.replace('_', ' ')}</Badge>
              </td>
              <td className="whitespace-nowrap">{fmtDate(d.created_at)}</td>
              <td className="text-right whitespace-nowrap">
                {d.network === 'MPESA' && d.status === 'pending' && (
                  <div className="flex gap-2 justify-end items-center" onClick={(e) => e.stopPropagation()}>
                    <span className="font-mono text-[#71789c]">{[d.tx_hash ?? 'no code', d.payer_phone ? `+${d.payer_phone}` : null].filter(Boolean).join(' · ')}</span>
                    <Btn variant="primary" disabled={busy || !rate} onClick={() => confirmMpesa(d)}>
                      Confirm {rate ? `KES ${Number(expectedKes(d)).toLocaleString()}` : ''}
                    </Btn>
                    <Btn variant="danger" disabled={busy} onClick={() => rejectMpesa(d)}>
                      Reject
                    </Btn>
                  </div>
                )}
              </td>
            </tr>
          ))}
        </Table>
        <p className="text-[10px] text-[#71789c] mt-3">To credit or debit a balance manually, open the user under Users → Manage.</p>
      </Card>

      {(selWithdrawal || selDeposit) && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm"
          onClick={closeDetail}
          role="dialog"
          aria-modal="true"
        >
          <div
            className="w-full max-w-lg max-h-[90vh] overflow-y-auto rounded-3xl bg-[#101224] border border-[#2a2e58] shadow-2xl p-5 sm:p-6"
            onClick={(e) => e.stopPropagation()}
          >
            {selWithdrawal && (
              <DetailBody
                title="Withdrawal request"
                status={selWithdrawal.status}
                tone={tone(selWithdrawal.status)}
                onClose={closeDetail}
                rows={[
                  ['User', userLabel(selWithdrawal.user_id)],
                  ['Network', `${selWithdrawal.network} (${selWithdrawal.asset})`],
                  [selWithdrawal.network === 'MPESA' ? 'Pay to M-Pesa number' : 'Destination address', selWithdrawal.network === 'MPESA' ? `+${selWithdrawal.address}` : selWithdrawal.address, true],
                  ['Amount requested', fmtMoney(selWithdrawal.amount)],
                  ['Fee', fmtMoney(selWithdrawal.fee)],
                  ['Net to pay out', withKes(selWithdrawal.net_amount, selWithdrawal.network)],
                  ['Requested', fmtDate(selWithdrawal.created_at)],
                  ['Payout code / hash', selWithdrawal.tx_hash ?? '—', true],
                  ['Rejection reason', selWithdrawal.rejection_reason ?? '—'],
                  ['Request ID', selWithdrawal.id, true],
                ]}
              >
                {selWithdrawal.status === 'requested' && (
                  <div className="pt-4 border-t border-[#202341] space-y-3">
                    {!action ? (
                      <div className="flex gap-2 justify-end">
                        <Btn variant="danger" onClick={() => { setAction({ id: selWithdrawal.id, kind: 'reject' }); setText(''); }}>Reject</Btn>
                        <Btn variant="primary" onClick={() => { setAction({ id: selWithdrawal.id, kind: 'approve' }); setText(''); }}>Approve</Btn>
                      </div>
                    ) : (
                      <>
                        <input
                          autoFocus
                          className={inputCls}
                          placeholder={action.kind === 'approve' ? 'Payout transaction hash / M-Pesa code' : 'Rejection reason'}
                          value={text}
                          onChange={(e) => setText(e.target.value)}
                        />
                        <div className="flex gap-2 justify-end">
                          <Btn onClick={() => setAction(null)}>Back</Btn>
                          <Btn
                            variant={action.kind === 'approve' ? 'primary' : 'danger'}
                            disabled={busy || text.trim().length < (action.kind === 'approve' ? 8 : 3)}
                            onClick={submit}
                          >
                            Confirm {action.kind}
                          </Btn>
                        </div>
                      </>
                    )}
                  </div>
                )}
              </DetailBody>
            )}
            {selDeposit && (
              <DetailBody
                title={selDeposit.network === 'MPESA' ? 'M-Pesa deposit' : 'Deposit'}
                status={selDeposit.status.replace('_', ' ')}
                tone={tone(selDeposit.status)}
                onClose={closeDetail}
                rows={[
                  ['User', userLabel(selDeposit.user_id)],
                  ['Network', `${selDeposit.network} (${selDeposit.asset})`],
                  ['Expected amount', withKes(selDeposit.expected_amount, selDeposit.network)],
                  ['Received amount', selDeposit.received_amount ? withKes(selDeposit.received_amount, selDeposit.network) : '—'],
                  ...(selDeposit.network === 'MPESA'
                    ? ([
                        ['Reference given to user', selDeposit.address, true],
                        ['Sent from number', selDeposit.payer_phone ? `+${selDeposit.payer_phone}` : 'Not provided', true],
                        ['M-Pesa code', selDeposit.tx_hash ?? 'Not provided', true],
                      ] as Row[])
                    : ([
                        ['Deposit address', selDeposit.address, true],
                        ['Transaction hash', selDeposit.tx_hash ?? '—', true],
                        ['Confirmations', `${selDeposit.confirmations} / ${selDeposit.required_confirmations}`],
                      ] as Row[])),
                  ['Created', fmtDate(selDeposit.created_at)],
                  ['Expires', fmtDate(selDeposit.expires_at)],
                  ['Confirmed', fmtDate(selDeposit.confirmed_at)],
                  ['Deposit ID', selDeposit.id, true],
                ]}
              >
                {selDeposit.network === 'MPESA' && selDeposit.status === 'pending' && (
                  <div className="pt-4 border-t border-[#202341] space-y-3">
                    <Field label={`KES received (expected ${expectedKes(selDeposit) ? `KES ${Number(expectedKes(selDeposit)).toLocaleString()}` : 'unknown'})`}>
                      <input className={inputCls} inputMode="numeric" placeholder={expectedKes(selDeposit)} value={customKes} onChange={(e) => setCustomKes(e.target.value)} />
                    </Field>
                    <div className="flex gap-2 justify-end">
                      <Btn variant="danger" disabled={busy} onClick={() => rejectMpesa(selDeposit)}>Reject</Btn>
                      <Btn variant="primary" disabled={busy} onClick={() => confirmMpesa(selDeposit, customKes || expectedKes(selDeposit))}>
                        Confirm {customKes ? `KES ${Number(customKes).toLocaleString()}` : 'expected amount'}
                      </Btn>
                    </div>
                  </div>
                )}
              </DetailBody>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

type Row = [label: string, value: string, mono?: boolean];

const DetailBody: React.FC<{
  title: string;
  status: string;
  tone: 'green' | 'red' | 'amber';
  rows: Row[];
  onClose: () => void;
  children?: React.ReactNode;
}> = ({ title, status, tone, rows, onClose, children }) => (
  <>
    <div className="flex items-start justify-between gap-3 mb-4">
      <div>
        <h3 className="text-base font-bold text-white mb-1.5">{title}</h3>
        <Badge tone={tone}>{status}</Badge>
      </div>
      <button onClick={onClose} aria-label="Close" className="p-1.5 rounded-xl text-[#7c83a4] hover:text-white hover:bg-[#1f213d] cursor-pointer">
        <X className="w-5 h-5" />
      </button>
    </div>
    <dl className="rounded-2xl bg-[#0b0c1c] border border-[#202341] divide-y divide-[#1a1d38] mb-4">
      {rows.map(([label, value, mono]) => (
        <div key={label} className="flex flex-col sm:flex-row sm:items-baseline gap-0.5 sm:gap-4 px-4 py-2.5">
          <dt className="sm:w-44 shrink-0 text-[10px] uppercase font-mono font-bold text-[#71789c]">{label}</dt>
          <dd className={`text-xs text-white break-all select-all flex-1 ${mono ? 'font-mono' : ''}`}>{value}</dd>
          {mono && value && value !== '—' && (
            <button type="button" onClick={() => void navigator.clipboard.writeText(value.replace(/^\+/, ''))} className="shrink-0 text-[10px] font-bold text-[#a488ff] hover:text-white cursor-pointer">Copy</button>
          )}
        </div>
      ))}
    </dl>
    {children}
  </>
);
