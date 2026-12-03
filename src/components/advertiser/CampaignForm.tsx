import React, { useState } from 'react';
import { ApiAsset } from '../../lib/api';
import { AdCampaign, CampaignInput, INDUSTRIES } from '../../lib/advertiserApi';
import { Btn, Card, Field, inputCls } from '../admin/ui';

const toLocal = (iso: string | null) => (iso ? new Date(new Date(iso).getTime() - new Date(iso).getTimezoneOffset() * 60000).toISOString().slice(0, 16) : '');
const toIso = (local: string) => (local ? new Date(local).toISOString() : null);

interface Props {
  campaign: AdCampaign | null;
  assets: ApiAsset[];
  saving: boolean;
  onSubmit: (input: CampaignInput) => void;
  onCancel: () => void;
}

export const CampaignForm: React.FC<Props> = ({ campaign, assets, saving, onSubmit, onCancel }) => {
  const usable = assets.filter((a) => a.status === 'ready');
  const [f, setF] = useState({
    name: campaign?.name ?? '',
    brand: campaign?.brand ?? '',
    category: campaign?.category ?? INDUSTRIES[0],
    description: campaign?.description ?? '',
    objective: campaign?.objective ?? '',
    asset_id: campaign?.asset_id ?? usable[0]?.id ?? '',
    reward_rate: campaign ? String(Number(campaign.reward_rate)) : '0.50',
    budget_total: campaign ? String(Number(campaign.budget_total)) : '100',
    daily_interaction_limit: String(campaign?.daily_interaction_limit ?? 1000),
    starts_at: toLocal(campaign?.starts_at ?? null),
    ends_at: toLocal(campaign?.ends_at ?? null),
    rating_prompt: campaign?.rating_prompt ?? 'How relevant was this ad to you?',
    question: campaign?.question ?? 'What was this ad promoting?',
    options: (campaign?.options ?? []).join(', '),
    correct_option: campaign?.correct_option ?? '',
    requires_feedback: campaign?.requires_feedback ?? false,
  });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setF({ ...f, [k]: e.target.type === 'checkbox' ? (e.target as HTMLInputElement).checked : e.target.value });

  const options = f.options.split(',').map((o) => o.trim()).filter(Boolean);
  const problems = [
    !f.name.trim() && 'name',
    !f.brand.trim() && 'brand',
    !f.description.trim() && 'description',
    !f.asset_id && 'a creative (add one under Creatives first)',
    options.length < 2 && 'at least 2 answer options',
    !(Number(f.reward_rate) > 0) && 'a reward rate above 0',
    !(Number(f.budget_total) > 0) && 'a budget above 0',
    f.correct_option && !options.includes(f.correct_option) && 'a correct answer that is one of the options',
    f.starts_at && f.ends_at && new Date(f.ends_at) <= new Date(f.starts_at) && 'an end date after the start date',
  ].filter(Boolean) as string[];

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    onSubmit({
      name: f.name.trim(),
      brand: f.brand.trim(),
      category: f.category,
      description: f.description.trim(),
      objective: f.objective.trim() || null,
      asset_id: f.asset_id || null,
      starts_at: toIso(f.starts_at),
      ends_at: toIso(f.ends_at),
      daily_interaction_limit: Math.max(1, Number(f.daily_interaction_limit) || 1000),
      reward_rate: Number(f.reward_rate).toFixed(2),
      budget_total: Number(f.budget_total).toFixed(2),
      rating_prompt: f.rating_prompt.trim(),
      question: f.question.trim(),
      options,
      correct_option: f.correct_option || null,
      requires_feedback: f.requires_feedback,
    });
  };

  return (
    <Card title={campaign ? `Edit: ${campaign.name}` : 'New campaign'} action={<Btn onClick={onCancel}>Cancel</Btn>}>
      <form onSubmit={submit} className="grid sm:grid-cols-2 gap-3">
        <Field label="Campaign name">
          <input className={inputCls} required value={f.name} onChange={set('name')} />
        </Field>
        <Field label="Brand">
          <input className={inputCls} required value={f.brand} onChange={set('brand')} />
        </Field>
        <Field label="Industry">
          <select className={inputCls} value={f.category} onChange={set('category')}>
            {INDUSTRIES.map((i) => (
              <option key={i}>{i}</option>
            ))}
          </select>
        </Field>
        <Field label="Creative">
          <select className={inputCls} value={f.asset_id} onChange={set('asset_id')}>
            {usable.length === 0 && <option value="">No ready creatives</option>}
            {usable.map((a) => (
              <option key={a.id} value={a.id}>
                {a.title ?? a.original_filename ?? a.id.slice(0, 8)} ({a.kind})
              </option>
            ))}
          </select>
        </Field>
        <Field label="Description (shown to viewers)" className="sm:col-span-2">
          <textarea className={inputCls} required rows={2} value={f.description} onChange={set('description')} />
        </Field>
        <Field label="Objective (internal, optional)" className="sm:col-span-2">
          <input className={inputCls} value={f.objective} onChange={set('objective')} />
        </Field>

        <Field label="Cost per verified view (USDT)">
          <input className={inputCls} type="number" min="0.01" step="0.01" required value={f.reward_rate} onChange={set('reward_rate')} />
        </Field>
        <Field label="Total budget (USDT)">
          <input className={inputCls} type="number" min="1" step="0.01" required value={f.budget_total} onChange={set('budget_total')} />
        </Field>
        <Field label="Daily view limit">
          <input className={inputCls} type="number" min="1" value={f.daily_interaction_limit} onChange={set('daily_interaction_limit')} />
        </Field>
        <p className="text-[11px] text-[#8e96b8] self-end pb-2">
          About {Number(f.reward_rate) > 0 ? Math.floor(Number(f.budget_total) / Number(f.reward_rate)) : 0} verified views at this budget.
        </p>
        <Field label="Starts (optional)">
          <input className={inputCls} type="datetime-local" value={f.starts_at} onChange={set('starts_at')} />
        </Field>
        <Field label="Ends (optional)">
          <input className={inputCls} type="datetime-local" value={f.ends_at} onChange={set('ends_at')} />
        </Field>

        <Field label="Rating prompt">
          <input className={inputCls} required value={f.rating_prompt} onChange={set('rating_prompt')} />
        </Field>
        <Field label="Viewer question">
          <input className={inputCls} required value={f.question} onChange={set('question')} />
        </Field>
        <Field label="Answer options (comma separated, min 2)">
          <input className={inputCls} required placeholder="e.g. A phone, A car, A drink" value={f.options} onChange={set('options')} />
        </Field>
        <Field label="Correct answer (optional comprehension check)">
          <select className={inputCls} value={f.correct_option} onChange={set('correct_option')}>
            <option value="">None: any answer counts</option>
            {options.map((o) => (
              <option key={o}>{o}</option>
            ))}
          </select>
        </Field>
        <label className="flex items-center gap-2 text-xs text-[#aab1d3] cursor-pointer sm:col-span-2">
          <input type="checkbox" checked={f.requires_feedback} onChange={set('requires_feedback')} /> Require written feedback from viewers (at least 10 characters)
        </label>

        <div className="flex items-center justify-end gap-3 sm:col-span-2">
          {problems.length > 0 && <span className="text-[11px] text-amber-300">Still needed: {problems.join(', ')}</span>}
          <Btn variant="primary" type="submit" disabled={problems.length > 0 || saving}>
            {saving ? 'Saving…' : campaign ? 'Save changes' : 'Create draft'}
          </Btn>
        </div>
        {!campaign && <p className="sm:col-span-2 text-[10px] text-[#71789c]">New campaigns are saved as drafts. Publish one from the list when you're ready for viewers to see it.</p>}
      </form>
    </Card>
  );
};
