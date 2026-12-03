import React, { useCallback, useEffect, useState } from 'react';
import { ApiAsset, ApiError } from '../../lib/api';
import { AdCampaign, CampaignInput, CampaignStats, advertiserApi } from '../../lib/advertiserApi';
import { Badge, Btn, Card, Table, errMsg, fmtMoney } from '../admin/ui';
import { CampaignForm } from './CampaignForm';
import { AdvertiserInsights } from './AdvertiserInsights';

type Notify = (msg: string, error?: boolean) => void;

const tone = (s: string) => (s === 'active' ? 'green' : s === 'paused' ? 'amber' : s === 'draft' ? 'violet' : 'gray');

export const AdvertiserCampaigns: React.FC<{ notify: Notify; focusId?: string | null }> = ({ notify, focusId }) => {
  const [campaigns, setCampaigns] = useState<AdCampaign[]>([]);
  const [assets, setAssets] = useState<ApiAsset[]>([]);
  const [stats, setStats] = useState<Record<string, CampaignStats>>({});
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState<{ campaign: AdCampaign | null } | null>(null);
  const [saving, setSaving] = useState(false);
  const [insightsId, setInsightsId] = useState<string | null>(focusId ?? null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [c, a, s] = await Promise.allSettled([advertiserApi.campaigns(), advertiserApi.assets(), advertiserApi.stats()]);
    if (c.status === 'fulfilled') setCampaigns(c.value);
    else notify(errMsg(c.reason), true);
    if (a.status === 'fulfilled') setAssets(a.value);
    if (s.status === 'fulfilled') setStats(Object.fromEntries(s.value.map((x) => [x.campaign_id, x])));
    setLoading(false);
  }, []);
  useEffect(() => {
    load();
  }, [load]);
  useEffect(() => {
    if (focusId) setInsightsId(focusId);
  }, [focusId]);

  const assetById = Object.fromEntries(assets.map((a) => [a.id, a]));

  const save = async (input: CampaignInput) => {
    setSaving(true);
    try {
      if (form?.campaign) {
        await advertiserApi.update(form.campaign.id, input);
        notify('Campaign updated.');
      } else {
        await advertiserApi.create(input);
        notify('Draft created. Publish it when you are ready.');
      }
      setForm(null);
      await load();
    } catch (e) {
      notify(errMsg(e), true);
    } finally {
      setSaving(false);
    }
  };

  const setStatus = async (c: AdCampaign, status: 'draft' | 'active' | 'paused', ok: string) => {
    try {
      await advertiserApi.setStatus(c.id, status);
      notify(ok);
      await load();
    } catch (e) {
      notify(errMsg(e), true);
    }
  };

  const remove = async (id: string) => {
    try {
      await advertiserApi.deleteDraft(id);
      notify('Draft deleted.');
      setConfirmDelete(null);
      if (insightsId === id) setInsightsId(null);
      await load();
    } catch (e) {
      notify(e instanceof ApiError ? e.message : errMsg(e), true);
      setConfirmDelete(null);
    }
  };

  if (form) return <CampaignForm campaign={form.campaign} assets={assets} saving={saving} onSubmit={save} onCancel={() => setForm(null)} />;

  return (
    <div className="space-y-5">
      <Card
        title="Campaigns"
        action={
          <Btn variant="primary" onClick={() => setForm({ campaign: null })}>
            + New campaign
          </Btn>
        }
      >
        <Table head={['Campaign', 'Status', 'Cost / view', 'Budget', 'Views', 'Rating', '']} isEmpty={!loading && campaigns.length === 0} empty="No campaigns yet. Add a creative, then create your first campaign.">
          {campaigns.map((c) => {
            const st = stats[c.id];
            const used = Number(c.budget_total) ? (Number(c.budget_spent) / Number(c.budget_total)) * 100 : 0;
            const thumb = c.asset_id ? assetById[c.asset_id]?.thumbnail_url : null;
            return (
              <React.Fragment key={c.id}>
                <tr className="align-middle">
                  <td className="py-2.5 pr-4">
                    <div className="flex items-center gap-3">
                      {thumb ? <img src={thumb} alt="" className="w-14 h-8 rounded object-cover shrink-0" loading="lazy" /> : <div className="w-14 h-8 rounded bg-[#161832] shrink-0" />}
                      <div className="min-w-0">
                        <div className="font-semibold text-white truncate max-w-[220px]" title={c.name}>{c.name}</div>
                        <div className="text-[#71789c]">{c.brand} · {c.category}</div>
                      </div>
                    </div>
                  </td>
                  <td className="pr-4"><Badge tone={tone(c.status)}>{c.status}</Badge></td>
                  <td className="pr-4 font-mono">{fmtMoney(c.reward_rate)}</td>
                  <td className="pr-4 min-w-[140px]">
                    <div className="font-mono text-[11px]">{fmtMoney(c.budget_spent)} / {fmtMoney(c.budget_total)}</div>
                    <div className="h-1 rounded-full bg-[#1d203a] mt-1 overflow-hidden">
                      <div className="h-full bg-gradient-to-r from-[#7d5dfc] to-emerald-400" style={{ width: `${Math.min(100, used)}%` }} />
                    </div>
                  </td>
                  <td className="pr-4 font-mono">{st?.verified_views ?? 0}</td>
                  <td className="pr-4 font-mono">{st && st.verified_views ? st.average_rating.toFixed(1) : '—'}</td>
                  <td className="text-right whitespace-nowrap">
                    <div className="flex gap-2 justify-end">
                      <Btn onClick={() => setInsightsId(c.id)}>Insights</Btn>
                      {c.status === 'draft' && <Btn variant="primary" onClick={() => setStatus(c, 'active', 'Campaign published.')}>Publish</Btn>}
                      {c.status === 'active' && <Btn onClick={() => setStatus(c, 'paused', 'Campaign paused.')}>Pause</Btn>}
                      {c.status === 'paused' && <Btn variant="primary" onClick={() => setStatus(c, 'active', 'Campaign resumed.')}>Resume</Btn>}
                      {(c.status === 'draft' || c.status === 'paused') && <Btn onClick={() => setForm({ campaign: c })}>Edit</Btn>}
                      {c.status === 'active' && <Btn onClick={() => setForm({ campaign: c })}>Edit</Btn>}
                      {c.status === 'draft' && <Btn variant="danger" onClick={() => setConfirmDelete(c.id)}>Delete</Btn>}
                    </div>
                  </td>
                </tr>
                {confirmDelete === c.id && (
                  <tr>
                    <td colSpan={7} className="py-3">
                      <div className="flex flex-wrap items-center gap-3 rounded-xl bg-red-950/30 border border-red-700/40 px-3 py-2 text-xs text-red-200">
                        <span className="flex-1">Delete the draft “{c.name}”? This cannot be undone.</span>
                        <Btn variant="danger" onClick={() => remove(c.id)}>Yes, delete</Btn>
                        <Btn onClick={() => setConfirmDelete(null)}>Cancel</Btn>
                      </div>
                    </td>
                  </tr>
                )}
              </React.Fragment>
            );
          })}
        </Table>
        <p className="text-[10px] text-[#71789c] mt-3">Campaigns that have run can be paused but not deleted. A campaign stops by itself when its budget or end date is reached.</p>
      </Card>

      {insightsId && <AdvertiserInsights campaignId={insightsId} onClose={() => setInsightsId(null)} notify={notify} />}
    </div>
  );
};
