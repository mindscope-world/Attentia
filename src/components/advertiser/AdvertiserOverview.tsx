import React, { useEffect, useState } from 'react';
import { CampaignStats, advertiserApi } from '../../lib/advertiserApi';
import { Badge, Btn, Card, Table, errMsg, fmtMoney } from '../admin/ui';

export const AdvertiserOverview: React.FC<{ onOpen: (id: string) => void; onNavigate: (tab: string) => void; notify: (m: string, e?: boolean) => void }> = ({
  onOpen,
  onNavigate,
  notify,
}) => {
  const [stats, setStats] = useState<CampaignStats[] | null>(null);

  useEffect(() => {
    advertiserApi.stats().then(setStats).catch((e) => notify(errMsg(e), true));
  }, []);

  if (!stats) return <p className="text-xs text-[#71789c]">Loading…</p>;

  const views = stats.reduce((s, c) => s + c.verified_views, 0);
  const started = stats.reduce((s, c) => s + c.started_interactions, 0);
  const spent = stats.reduce((s, c) => s + c.budget_spent, 0);
  const budget = stats.reduce((s, c) => s + c.budget_total, 0);
  const rated = stats.filter((c) => c.verified_views > 0);
  const rating = rated.length ? rated.reduce((s, c) => s + c.average_rating * c.verified_views, 0) / views : 0;
  const live = stats.filter((c) => c.status === 'active').length;

  const tiles: [string, string][] = [
    ['Live campaigns', String(live)],
    ['Verified views', String(views)],
    ['Completion rate', started ? `${Math.round((views / started) * 100)}%` : '—'],
    ['Average rating', views ? `${rating.toFixed(1)} / 5` : '—'],
    ['Spend', fmtMoney(spent)],
    ['Cost per verified view', views ? fmtMoney(spent / views) : '—'],
    ['Budget allocated', fmtMoney(budget)],
    ['Budget remaining', fmtMoney(Math.max(0, budget - spent))],
  ];

  return (
    <div className="space-y-5">
      {stats.length === 0 && (
        <Card>
          <p className="text-sm text-white font-bold mb-1">Welcome</p>
          <p className="text-xs text-[#8e96b8] mb-4">Add a creative, create a campaign with a budget, and publish it. Verified viewers will start engaging with it.</p>
          <div className="flex gap-2">
            <Btn variant="primary" onClick={() => onNavigate('creatives')}>Add a creative</Btn>
            <Btn onClick={() => onNavigate('campaigns')}>Create a campaign</Btn>
          </div>
        </Card>
      )}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {tiles.map(([label, value]) => (
          <Card key={label} className="!p-4">
            <p className="text-[10px] uppercase font-mono text-[#71789c]">{label}</p>
            <p className="text-xl font-extrabold text-white font-mono mt-1">{value}</p>
          </Card>
        ))}
      </div>

      {stats.length > 0 && (
        <Card title="Campaign performance">
          <Table head={['Campaign', 'Status', 'Views', 'Completion', 'Rating', 'Budget used', 'Cost / view', '']}>
            {stats.map((c) => (
              <tr key={c.campaign_id}>
                <td className="py-2.5 pr-4">
                  <div className="font-semibold text-white">{c.name}</div>
                  <div className="text-[#71789c]">{c.brand}</div>
                </td>
                <td className="pr-4"><Badge tone={c.status === 'active' ? 'green' : c.status === 'paused' ? 'amber' : c.status === 'draft' ? 'violet' : 'gray'}>{c.status}</Badge></td>
                <td className="pr-4 font-mono">{c.verified_views}</td>
                <td className="pr-4 font-mono">{Math.round(c.completion_rate * 100)}%</td>
                <td className="pr-4 font-mono">{c.verified_views ? c.average_rating.toFixed(1) : '—'}</td>
                <td className="pr-4 font-mono">{Math.round(c.budget_utilization * 100)}%</td>
                <td className="pr-4 font-mono">{c.cost_per_verified_interaction == null ? '—' : fmtMoney(c.cost_per_verified_interaction)}</td>
                <td className="text-right"><Btn onClick={() => onOpen(c.campaign_id)}>Insights</Btn></td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
    </div>
  );
};
