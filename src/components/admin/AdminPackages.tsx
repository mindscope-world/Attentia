import React, { useCallback, useEffect, useState } from 'react';
import { ApiPackageFull } from '../../lib/api';
import { adminApi } from '../../lib/adminApi';
import { Badge, Btn, Card, Field, errMsg, inputCls } from './ui';

interface Draft {
  price: string;
  daily_quota: string;
  min_withdrawal: string;
  fee_pct: string; // shown as a percentage, stored as a fraction
  referral_commission_pct: string; // shown as a percentage, stored as a fraction
  referral_min_invites: string;
  referral_min_depositors: string;
  free_ads: string;
  reward_per_ad: string;
  min_ads: string;
  deposit_fee_pct: string;
  is_active: boolean;
}

const toDraft = (p: ApiPackageFull & { min_withdrawal?: string; withdrawal_fee_pct?: string }): Draft => ({
  price: String(Number(p.price)),
  daily_quota: String(p.daily_quota),
  min_withdrawal: String(Number(p.min_withdrawal ?? 0)),
  fee_pct: String(+(Number(p.withdrawal_fee_pct ?? 0) * 100).toFixed(2)),
  referral_commission_pct: String(+(Number(p.referral_commission_pct ?? 0) * 100).toFixed(2)),
  referral_min_invites: String(p.referral_min_invites ?? 3),
  referral_min_depositors: String(p.referral_min_depositors ?? 2),
  free_ads: String(p.free_ads ?? 0),
  reward_per_ad: String(Number(p.reward_per_ad ?? 0)),
  min_ads: String(p.min_ads ?? 3),
  deposit_fee_pct: String(+(Number(p.deposit_fee_pct ?? 0) * 100).toFixed(2)),
  is_active: p.is_active,
});

export const AdminPackages: React.FC<{ notify: (msg: string, error?: boolean) => void }> = ({ notify }) => {
  const [packages, setPackages] = useState<ApiPackageFull[]>([]);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [saving, setSaving] = useState<string | null>(null);

  const load = useCallback(() => {
    adminApi
      .packages()
      .then((list) => {
        setPackages(list);
        setDrafts(Object.fromEntries(list.map((p) => [p.id, toDraft(p)])));
      })
      .catch((e) => notify(errMsg(e), true));
  }, [notify]);
  useEffect(load, [load]);

  const set = (id: string, patch: Partial<Draft>) => setDrafts((d) => ({ ...d, [id]: { ...d[id], ...patch } }));

  const save = async (p: ApiPackageFull) => {
    const d = drafts[p.id];
    const price = Number(d.price);
    const quota = Number(d.daily_quota);
    const minW = Number(d.min_withdrawal);
    const fee = Number(d.fee_pct);
    const commission = Number(d.referral_commission_pct);
    const minInvites = Number(d.referral_min_invites);
    const minDepositors = Number(d.referral_min_depositors);
    const freeAds = Number(d.free_ads);
    const rewardPerAd = Number(d.reward_per_ad);
    const minAds = Number(d.min_ads);
    const depositFee = Number(d.deposit_fee_pct);
    if (
      !(price > 0) || !Number.isInteger(quota) || quota <= 0 || minW < 0 || !(fee >= 0 && fee < 100) ||
      !(commission >= 0 && commission <= 100) || !Number.isInteger(minInvites) || minInvites < 0 ||
      !Number.isInteger(minDepositors) || minDepositors < 0 || minDepositors > minInvites ||
      !Number.isInteger(freeAds) || freeAds < 0 ||
      !(rewardPerAd >= 0) || !Number.isInteger(minAds) || minAds < 0 ||
      !(depositFee >= 0 && depositFee < 1)
    ) {
      notify('Check the values: price and daily tasks above 0, fee/commission between 0-100%, deposits required cannot exceed invites required, free videos and ads watched whole numbers, deposit fee 0-100%.', true);
      return;
    }
    setSaving(p.id);
    try {
      await adminApi.updatePackage(p.id, {
        price: price.toFixed(2),
        daily_quota: quota,
        min_withdrawal: minW.toFixed(2),
        withdrawal_fee_pct: (fee / 100).toFixed(4),
        referral_commission_pct: (commission / 100).toFixed(4),
        referral_min_invites: minInvites,
        referral_min_depositors: minDepositors,
        free_ads: freeAds,
        reward_per_ad: rewardPerAd.toFixed(4),
        min_ads: minAds,
        deposit_fee_pct: (depositFee / 100).toFixed(4),
        is_active: d.is_active,
      });
      notify(`${p.name} updated.`);
      load();
    } catch (e) {
      notify(errMsg(e), true);
    } finally {
      setSaving(null);
    }
  };

  const [fees, setFeesState] = useState({ deposit: '0', withdrawal: '' });
  const [savingFees, setSavingFees] = useState(false);
  const [rules, setRules] = useState({ min_invites: '3', min_depositors: '2', min_ads: '3' });
  const [savingRules, setSavingRules] = useState(false);
  useEffect(() => {
    adminApi
      .withdrawalRules()
      .then((r) => setRules({ min_invites: String(r.min_invites), min_depositors: String(r.min_depositors), min_ads: String(r.min_ads) }))
      .catch((e) => notify(errMsg(e), true));
  }, [notify]);
  const saveRules = async () => {
    const body = { min_invites: Number(rules.min_invites), min_depositors: Number(rules.min_depositors), min_ads: Number(rules.min_ads) };
    if (Object.values(body).some((n) => !Number.isInteger(n) || n < 0)) {
      notify('Enter whole numbers (0 or more).', true);
      return;
    }
    if (body.min_depositors > body.min_invites) {
      notify('Friends who deposited cannot exceed friends invited.', true);
      return;
    }
    setSavingRules(true);
    try {
      await adminApi.setWithdrawalRules(body);
      notify('Withdrawal requirements updated.');
    } catch (e) {
      notify(errMsg(e), true);
    } finally {
      setSavingRules(false);
    }
  };
  useEffect(() => {
    adminApi
      .fees()
      .then((f) => setFeesState({ deposit: String(Number(f.deposit_fee_pct)), withdrawal: f.withdrawal_fee_pct == null ? '' : String(Number(f.withdrawal_fee_pct)) }))
      .catch((e) => notify(errMsg(e), true));
  }, [notify]);

  const [earn, setEarn] = useState({ per_ad: '', commission: '0' });
  const [savingEarn, setSavingEarn] = useState(false);
  useEffect(() => {
    adminApi
      .earnings()
      .then((e) => setEarn({ per_ad: e.reward_per_ad == null ? '' : String(Number(e.reward_per_ad)), commission: String(Number(e.referral_commission_pct)) }))
      .catch((e) => notify(errMsg(e), true));
  }, [notify]);
  const saveEarn = async () => {
    const perAd = earn.per_ad.trim() === '' ? null : Number(earn.per_ad);
    const pct = Number(earn.commission);
    if ((perAd !== null && !(perAd > 0 && perAd <= 1000)) || !(pct >= 0 && pct <= 100)) {
      notify('Amount per ad must be above 0, and the commission between 0% and 100%.', true);
      return;
    }
    setSavingEarn(true);
    try {
      await adminApi.setEarnings({ reward_per_ad: perAd === null ? null : String(perAd), referral_commission_pct: String(pct) });
      notify('Earnings settings updated.');
    } catch (e) {
      notify(errMsg(e), true);
    } finally {
      setSavingEarn(false);
    }
  };

  const saveFees = async () => {
    const dep = Number(fees.deposit);
    const wd = fees.withdrawal.trim() === '' ? null : Number(fees.withdrawal);
    if (!(dep >= 0 && dep <= 50) || (wd !== null && !(wd >= 0 && wd <= 50))) {
      notify('Fees must be between 0% and 50%.', true);
      return;
    }
    setSavingFees(true);
    try {
      await adminApi.setFees({ deposit_fee_pct: String(dep), withdrawal_fee_pct: wd === null ? null : String(wd) });
      notify('Platform fees updated.');
    } catch (e) {
      notify(errMsg(e), true);
    } finally {
      setSavingFees(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card title="Earnings (all users)">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
          <Field label="Amount earned per ad (USD)">
            <input className={inputCls} type="number" min="0" step="0.01" placeholder="Empty = each campaign's own rate" value={earn.per_ad} onChange={(e) => setEarn((x) => ({ ...x, per_ad: e.target.value }))} />
          </Field>
          <Field label="Referral commission per invite (%)">
            <input className={inputCls} type="number" min="0" max="100" step="0.1" value={earn.commission} onChange={(e) => setEarn((x) => ({ ...x, commission: e.target.value }))} />
          </Field>
          <Btn variant="primary" disabled={savingEarn} onClick={saveEarn}>{savingEarn ? 'Saving…' : 'Save earnings'}</Btn>
        </div>
        <p className="text-[11px] text-[#71789c] mt-3">
          Every verified ad credits the user this exact amount. The commission is the share of an invited friend's package price credited to the person who invited them, the moment that package is
          paid for. It goes to a separate referral balance that you pay out from Funds, by the same method the friend used to deposit.
        </p>
      </Card>
      <Card title="Withdrawal requirements (all users)">
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
          <Field label="Friends invited">
            <input className={inputCls} type="number" min="0" step="1" value={rules.min_invites} onChange={(e) => setRules((r) => ({ ...r, min_invites: e.target.value }))} />
          </Field>
          <Field label="…of whom deposited">
            <input className={inputCls} type="number" min="0" step="1" value={rules.min_depositors} onChange={(e) => setRules((r) => ({ ...r, min_depositors: e.target.value }))} />
          </Field>
          <Field label="Ads watched with a package">
            <input className={inputCls} type="number" min="0" step="1" value={rules.min_ads} onChange={(e) => setRules((r) => ({ ...r, min_ads: e.target.value }))} />
          </Field>
          <Btn variant="primary" disabled={savingRules} onClick={saveRules}>{savingRules ? 'Saving…' : 'Save requirements'}</Btn>
        </div>
        <p className="text-[11px] text-[#71789c] mt-3">
          A user can only withdraw once they have invited this many friends (signed up with their referral code), enough of those friends have a confirmed deposit, and they have
          watched the ads. Set a value to 0 to switch that requirement off. Takes effect immediately for everyone.
        </p>
      </Card>

      <Card title="Platform fees">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
          <Field label="Deposit fee (% on top of the package price)">
            <input className={inputCls} type="number" min="0" max="50" step="0.01" value={fees.deposit} onChange={(e) => setFeesState((f) => ({ ...f, deposit: e.target.value }))} />
          </Field>
          <Field label="Withdrawal fee (% of the amount)">
            <input className={inputCls} type="number" min="0" max="50" step="0.01" placeholder="blank = use each package's fee" value={fees.withdrawal} onChange={(e) => setFeesState((f) => ({ ...f, withdrawal: e.target.value }))} />
          </Field>
          <Btn variant="primary" disabled={savingFees} onClick={saveFees}>{savingFees ? 'Saving…' : 'Save fees'}</Btn>
        </div>
        <p className="text-[11px] text-[#71789c] mt-3">
          The deposit fee is added to what the participant pays (price + fee) and is booked as platform revenue; the package is credited at its normal price.
          A withdrawal fee set here applies to every package; leave it blank to keep the per-package fees below. Changes apply to deposits and withdrawals created from now on.
        </p>
      </Card>
      <p className="text-xs text-[#8f96b9]">
        The deposit amount is the package price in USD (M-Pesa is converted to KES at the live rate). A new price applies to deposits started after you save;
        deposits already waiting for payment keep the amount they were created with.
      </p>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {packages.map((p) => {
          const d = drafts[p.id];
          if (!d) return null;
          return (
            <Card key={p.id} title={p.name} action={<Badge tone={d.is_active ? 'green' : 'gray'}>{p.code}</Badge>}>
              <div className="space-y-3">
                <Field label="Deposit amount (USD)">
                  <input className={inputCls} type="number" min="0.01" step="0.01" value={d.price} onChange={(e) => set(p.id, { price: e.target.value })} />
                </Field>
                <Field label="Daily tasks">
                  <input className={inputCls} type="number" min="1" step="1" value={d.daily_quota} onChange={(e) => set(p.id, { daily_quota: e.target.value })} />
                </Field>
                <Field label="Minimum withdrawal (USD)">
                  <input className={inputCls} type="number" min="0" step="0.01" value={d.min_withdrawal} onChange={(e) => set(p.id, { min_withdrawal: e.target.value })} />
                </Field>
                <Field label="Withdrawal fee (%) — used when no platform withdrawal fee is set">
                  <input className={inputCls} type="number" min="0" max="99.99" step="0.01" value={d.fee_pct} onChange={(e) => set(p.id, { fee_pct: e.target.value })} />
                </Field>
                <Field label="Referral commission (%) of each invited friend's package price">
                  <input className={inputCls} type="number" min="0" max="100" step="0.1" value={d.referral_commission_pct} onChange={(e) => set(p.id, { referral_commission_pct: e.target.value })} />
                </Field>
                <Field label="Friends invited required (per tier)">
                  <input className={inputCls} type="number" min="0" step="1" value={d.referral_min_invites} onChange={(e) => set(p.id, { referral_min_invites: e.target.value })} />
                </Field>
                <Field label="…of whom must deposit (per tier)">
                  <input className={inputCls} type="number" min="0" step="1" value={d.referral_min_depositors} onChange={(e) => set(p.id, { referral_min_depositors: e.target.value })} />
                </Field>
                <Field label="Free videos (per tier)">
                  <input className={inputCls} type="number" min="0" step="1" value={d.free_ads} onChange={(e) => set(p.id, { free_ads: e.target.value })} />
                </Field>
                <Field label="Earnings per ad (USD, per tier)">
                  <input className={inputCls} type="number" min="0" step="0.01" value={d.reward_per_ad} onChange={(e) => set(p.id, { reward_per_ad: e.target.value })} />
                </Field>
                <Field label="Ads to watch before withdrawal (per tier)">
                  <input className={inputCls} type="number" min="0" step="1" value={d.min_ads} onChange={(e) => set(p.id, { min_ads: e.target.value })} />
                </Field>
                <Field label="Deposit fee (% of package price, per tier)">
                  <input className={inputCls} type="number" min="0" max="99.99" step="0.01" value={d.deposit_fee_pct} onChange={(e) => set(p.id, { deposit_fee_pct: e.target.value })} />
                </Field>
                <label className="flex items-center gap-2 text-xs text-[#aab1d3] cursor-pointer">
                  <input type="checkbox" checked={d.is_active} onChange={(e) => set(p.id, { is_active: e.target.checked })} />
                  Available to buy
                </label>
                <Btn variant="primary" className="w-full" disabled={saving === p.id} onClick={() => save(p)}>
                  {saving === p.id ? 'Saving…' : 'Save changes'}
                </Btn>
              </div>
            </Card>
          );
        })}
      </div>
    </div>
  );
};
