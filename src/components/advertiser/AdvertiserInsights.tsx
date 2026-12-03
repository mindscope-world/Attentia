import React, { useEffect, useState } from 'react';
import { CampaignInsights, advertiserApi } from '../../lib/advertiserApi';
import { Btn, Card, errMsg, fmtDate, fmtMoney } from '../admin/ui';

export const AdvertiserInsights: React.FC<{ campaignId: string; onClose: () => void; notify: (m: string, e?: boolean) => void }> = ({
  campaignId,
  onClose,
  notify,
}) => {
  const [d, setD] = useState<CampaignInsights | null>(null);

  useEffect(() => {
    setD(null);
    advertiserApi.insights(campaignId).then(setD).catch((e) => notify(errMsg(e), true));
  }, [campaignId]);

  if (!d) return <Card title="Engagement">Loading…</Card>;

  const tiles: [string, string][] = [
    ['Verified views', String(d.verified_views)],
    ['Started', String(d.started_interactions)],
    ['Completion rate', `${Math.round(d.completion_rate * 100)}%`],
    ['Average rating', d.verified_views ? `${d.average_rating.toFixed(1)} / 5` : '—'],
    ['Cost per verified view', d.cost_per_verified_interaction == null ? '—' : fmtMoney(d.cost_per_verified_interaction)],
    ['Budget used', `${Math.round(d.budget_utilization * 100)}% (${fmtMoney(d.budget_spent)} of ${fmtMoney(d.budget_total)})`],
  ];
  const answers = Object.entries(d.answer_distribution).filter(([a]) => a);
  const maxAnswer = Math.max(1, ...answers.map(([, n]) => n));

  return (
    <Card title={`Engagement: ${d.name}`} action={<Btn onClick={onClose}>Close</Btn>}>
      <div className="grid grid-cols-2 lg:grid-cols-3 gap-3 mb-5">
        {tiles.map(([k, v]) => (
          <div key={k} className="rounded-xl bg-[#0b0c1c] border border-[#1f223f] p-3">
            <p className="text-[10px] uppercase font-mono text-[#71789c]">{k}</p>
            <p className="text-sm font-extrabold text-white font-mono mt-1">{v}</p>
          </div>
        ))}
      </div>

      <div className="grid lg:grid-cols-2 gap-5">
        <div>
          <h3 className="text-[10px] uppercase font-mono font-bold text-[#71789c] mb-3">Viewer answers</h3>
          {answers.length === 0 && <p className="text-xs text-[#71789c]">No verified answers yet.</p>}
          <ul className="space-y-2">
            {answers.map(([a, n]) => (
              <li key={a} className="text-xs">
                <div className="flex justify-between text-[#c4c9e2]">
                  <span>{a}</span>
                  <span className="font-mono">{n}</span>
                </div>
                <div className="h-1.5 rounded-full bg-[#1d203a] mt-1 overflow-hidden">
                  <div className="h-full bg-gradient-to-r from-[#7d5dfc] to-emerald-400" style={{ width: `${(n / maxAnswer) * 100}%` }} />
                </div>
              </li>
            ))}
          </ul>
        </div>

        <div>
          <h3 className="text-[10px] uppercase font-mono font-bold text-[#71789c] mb-3">Recent feedback ({d.feedback_count} written)</h3>
          <ul className="space-y-2 max-h-64 overflow-y-auto pr-1">
            {d.recent_feedback.length === 0 && <li className="text-xs text-[#71789c]">No feedback yet.</li>}
            {d.recent_feedback.map((f, i) => (
              <li key={i} className="rounded-lg bg-[#0b0c1c] border border-[#1f223f] px-3 py-2 text-xs">
                <div className="flex justify-between text-[#aab1d3]">
                  <span className="text-amber-300">{'★'.repeat(f.rating ?? 0)}{'☆'.repeat(5 - (f.rating ?? 0))}</span>
                  <span className="text-[#71789c]">{fmtDate(f.at)}</span>
                </div>
                {f.answer && <p className="text-[#71789c] mt-0.5">Answered: {f.answer}</p>}
                {f.feedback && <p className="text-[#c4c9e2] mt-1">{f.feedback}</p>}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </Card>
  );
};
