import { api, ApiAsset, ApiFees, ApiMpesaInfo, ApiPackageFull, Role } from './api';

export interface AdminUser {
  id: string;
  email: string;
  username: string;
  full_name: string | null;
  phone: string | null;
  role: Role;
  kyc_status: 'none' | 'pending' | 'verified' | 'rejected';
  is_active: boolean;
  banned_at: string | null;
  ban_reason: string | null;
  created_at: string;
  available?: string;
}

export interface LedgerRow {
  id: string;
  account: string;
  entry_type: string;
  amount: string;
  description: string | null;
  created_at: string;
}

export interface AdminUserDetail {
  user: AdminUser;
  balances: Record<string, string>;
  recent_ledger: LedgerRow[];
  withdrawals_pending: number;
  verified_tasks: number;
}

export interface AdminWithdrawal {
  id: string;
  user_id: string;
  network: string;
  asset: string;
  address: string;
  amount: string;
  fee: string;
  net_amount: string;
  status: 'requested' | 'completed' | 'rejected';
  tx_hash: string | null;
  rejection_reason: string | null;
  created_at: string;
}

export interface AdminDeposit {
  id: string;
  user_id: string;
  network: string;
  asset: string;
  address: string;
  expected_amount: string;
  received_amount: string | null;
  tx_hash: string | null;
  payer_phone: string | null;
  confirmations: number;
  required_confirmations: number;
  status: string;
  created_at: string;
  expires_at: string;
  confirmed_at: string | null;
}

export type CampaignStatus = 'draft' | 'active' | 'paused' | 'completed' | 'expired';

export interface AdminCampaign {
  id: string;
  name: string;
  brand: string;
  category: string;
  description: string;
  is_demo: boolean;
  status: CampaignStatus;
  reward_rate: string;
  budget_total: string;
  budget_spent: string;
  asset_id: string | null;
  rating_prompt: string;
  question: string;
  options: string[];
  correct_option: string | null;
  display_seconds: number;
  min_watch_pct: number;
  created_at: string;
}

export type LinkStatus = 'pending' | 'active' | 'paused' | 'declined' | 'removed' | 'completed' | 'expired';

export interface AdLink {
  id: string;
  youtube_id: string;
  url: string;
  title: string | null;
  channel_title: string | null;
  description: string | null;
  thumbnail_url: string | null;
  embed_url: string;
  duration_seconds: number | null;
  category: string | null;
  source: 'fetched' | 'existing';
  status: LinkStatus;
  campaign_id: string | null;
  created_at: string;
  decided_at: string | null;
}

export interface AdDefaults {
  reward_rate: string;
  budget_total: string;
  is_demo: boolean;
}

export interface NewAd {
  url: string;
  durationSeconds?: number;
  name: string;
  brand: string;
  category: string;
  description: string;
  rewardRate: string;
  budget: string;
  question: string;
  options: string[];
  isDemo: boolean;
}

export interface AdminStats {
  registered_users: number;
  registered_participants: number;
  active_participants_7d: number;
  active_campaigns: number;
  total_interactions: number;
  verified_tasks: number;
  rejected_tasks: number;
  suspicious_playback_events: number;
  campaign_spend: number;
  rewards_credited: number;
  reward_liabilities: number;
  deposit_volume: number;
  withdrawal_volume: number;
  withdrawals_awaiting_review: number;
}

const qs = (params: Record<string, string | boolean | undefined>) => {
  const p = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => v !== undefined && v !== '' && p.set(k, String(v)));
  const s = p.toString();
  return s ? `?${s}` : '';
};

export interface PackageUpdate {
  price?: string;
  daily_quota?: number;
  min_withdrawal?: string;
  withdrawal_fee_pct?: string;
  is_active?: boolean;
  /** % of an invitee's package price credited to their referrer (per tier). */
  referral_commission_pct?: string;
  /** Friends that must sign up with the user's code before withdrawing (per tier). */
  referral_min_invites?: number;
  /** Of those, how many must have made a confirmed deposit (per tier). */
  referral_min_depositors?: number;
  /** Free videos a user on this tier can watch (in addition to the daily paid quota). */
  free_ads?: number;
  /** USD the user earns per verified ad on this tier (0 = campaign's own rate). */
  reward_per_ad?: string;
  /** Ads to watch with an active package before the first withdrawal (this tier). */
  min_ads?: number;
  /** Deposit fee as a fraction of the package price, specific to this tier. */
  deposit_fee_pct?: string;
}

export interface AdminEarnings {
  reward_per_ad: string | null;
  referral_commission_pct: string;
}

export interface AdminReferralBalance {
  user_id: string;
  username: string;
  email: string;
  balance: string;
  medium: string | null;
  destination: string | null;
  kes_equivalent: string | null;
}

export interface WithdrawalRules {
  min_invites: number;
  min_depositors: number;
  min_ads: number;
}

export const adminApi = {
  withdrawalRules: () => api.get<WithdrawalRules>('/payments/admin/withdrawal-rules'),
  setWithdrawalRules: (body: WithdrawalRules) => api.put<WithdrawalRules>('/payments/admin/withdrawal-rules', body),
  earnings: () => api.get<AdminEarnings>('/payments/admin/earnings'),
  setEarnings: (body: AdminEarnings) => api.put<AdminEarnings>('/payments/admin/earnings', body),
  referralBalances: () => api.get<AdminReferralBalance[]>('/payments/admin/referral-balances'),
  payReferral: (body: { user_id: string; amount: string; reference: string | null }) => api.post<AdminReferralBalance | null>('/payments/admin/referral-payouts', body),
  fees: () => api.get<ApiFees>('/payments/admin/fees'),
  setFees: (body: { deposit_fee_pct: string; withdrawal_fee_pct: string | null }) => api.put<ApiFees>('/payments/admin/fees', body),
  packages: () => api.get<ApiPackageFull[]>('/packages?include_inactive=true'),
  updatePackage: (id: string, body: PackageUpdate) => api.patch<ApiPackageFull>(`/packages/${id}`, body),
  stats: () => api.get<AdminStats>('/analytics/admin'),

  users: (f: { q?: string; role?: string; banned?: boolean } = {}) =>
    api.get<AdminUser[]>(`/admin/users${qs({ ...f, limit: '500' })}`),
  userDetail: (id: string) => api.get<AdminUserDetail>(`/admin/users/${id}`),
  updateUser: (id: string, body: Partial<Pick<AdminUser, 'role' | 'kyc_status'>>) =>
    api.patch<AdminUser>(`/users/${id}`, body),
  ban: (id: string, reason: string) => api.post<AdminUser>(`/admin/users/${id}/ban`, { reason }),
  deleteUser: (id: string, confirmUsername: string) =>
    api.delete<void>(`/admin/users/${id}?confirm=${encodeURIComponent(confirmUsername)}`),
  unban: (id: string) => api.post<AdminUser>(`/admin/users/${id}/unban`),
  adjust: (id: string, amount: string, reason: string) =>
    api.post<AdminUserDetail>(`/admin/users/${id}/adjust`, { amount, reason }),

  withdrawals: (status?: string) => api.get<AdminWithdrawal[]>(`/payments/admin/withdrawals${qs({ status_: status })}`),
  approveWithdrawal: (id: string, txHash: string) =>
    api.post<AdminWithdrawal>(`/payments/admin/withdrawals/${id}/approve`, { tx_hash: txHash }),
  rejectWithdrawal: (id: string, reason: string) =>
    api.post<AdminWithdrawal>(`/payments/admin/withdrawals/${id}/reject`, { reason }),
  deposits: () => api.get<AdminDeposit[]>('/admin/deposits'),
  confirmMpesaDeposit: (id: string, amountKes: string) =>
    api.post<AdminDeposit>(`/payments/admin/deposits/${id}/mpesa-confirm`, { amount_kes: amountKes }),
  mpesaSettings: () => api.get<ApiMpesaInfo>('/payments/admin/mpesa-settings'),
  saveMpesaSettings: (phone: string, accountName: string) =>
    api.put<ApiMpesaInfo>('/payments/admin/mpesa-settings', { phone, account_name: accountName }),
  rejectMpesaDeposit: (id: string) => api.post<AdminDeposit>(`/payments/admin/deposits/${id}/mpesa-reject`, {}),

  campaigns: () => api.get<AdminCampaign[]>('/campaigns'),
  setCampaignStatus: (id: string, status: CampaignStatus) =>
    api.post<AdminCampaign>(`/campaigns/${id}/status`, { status }),
  asset: (id: string) => api.get<ApiAsset>(`/assets/${id}`),
  adLinks: (f: { status?: string; q?: string } = {}) => api.get<AdLink[]>(`/admin/ad-links${qs({ status_: f.status, q: f.q })}`),
  fetchAds: (count = 20) => api.post<{ added: number; items: AdLink[] }>('/admin/ad-links/fetch', { count }),
  approveLink: (id: string, d: AdDefaults) => api.post<AdLink>(`/admin/ad-links/${id}/approve`, d),
  pauseLink: (id: string, d: AdDefaults) => api.post<AdLink>(`/admin/ad-links/${id}/pause`, d),
  declineLink: (id: string, force = false) => api.post<AdLink>(`/admin/ad-links/${id}/decline${qs({ force })}`),
  deleteCampaign: (id: string, force = false) => api.delete<void>(`/admin/campaigns/${id}${qs({ force })}`),

  /** Register the YouTube video, create the campaign and publish it. */
  async createAd(ad: NewAd): Promise<AdminCampaign> {
    const asset = await api.post<ApiAsset>('/assets/youtube', {
      url: ad.url,
      duration_seconds: ad.durationSeconds,
    });
    const campaign = await api.post<AdminCampaign>('/campaigns', {
      name: ad.name,
      brand: ad.brand,
      category: ad.category,
      description: ad.description,
      is_demo: ad.isDemo,
      asset_id: asset.id,
      reward_rate: ad.rewardRate,
      budget_total: ad.budget,
      rating_prompt: 'How relevant was this ad to you?',
      question: ad.question,
      options: ad.options,
    });
    return api.post<AdminCampaign>(`/campaigns/${campaign.id}/status`, { status: 'active' });
  },
};
