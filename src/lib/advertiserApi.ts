import { api, ApiAsset } from './api';

export type CampaignStatus = 'draft' | 'active' | 'paused' | 'completed' | 'expired';

export interface AdCampaign {
  id: string;
  asset_id: string | null;
  name: string;
  brand: string;
  category: string;
  description: string;
  objective: string | null;
  is_demo: boolean;
  status: CampaignStatus;
  starts_at: string | null;
  ends_at: string | null;
  daily_interaction_limit: number;
  reward_rate: string;
  budget_total: string;
  budget_spent: string;
  rating_prompt: string;
  question: string;
  options: string[];
  correct_option: string | null;
  requires_feedback: boolean;
  created_at: string;
}

export interface CampaignInput {
  name: string;
  brand: string;
  category: string;
  description: string;
  objective?: string | null;
  asset_id: string | null;
  starts_at?: string | null;
  ends_at?: string | null;
  daily_interaction_limit: number;
  reward_rate: string;
  budget_total: string;
  rating_prompt: string;
  question: string;
  options: string[];
  correct_option?: string | null;
  requires_feedback: boolean;
}

export interface CampaignStats {
  campaign_id: string;
  name: string;
  brand: string;
  status: CampaignStatus;
  started_interactions: number;
  verified_views: number;
  completion_rate: number;
  average_rating: number;
  feedback_count: number;
  budget_total: number;
  budget_spent: number;
  budget_utilization: number;
  cost_per_verified_interaction: number | null;
}

export interface CampaignInsights extends CampaignStats {
  answer_distribution: Record<string, number>;
  recent_feedback: { rating: number | null; answer: string | null; feedback: string | null; at: string | null }[];
}

export const INDUSTRIES = [
  'Technology',
  'Financial Services',
  'Consumer Goods',
  'Telecommunications',
  'E-commerce',
  'Education',
  'Automotive',
  'Travel',
  'Food & Beverage',
  'Health & Fitness',
  'Entertainment & Media',
];

export const advertiserApi = {
  campaigns: () => api.get<AdCampaign[]>('/campaigns'),
  create: (body: CampaignInput) => api.post<AdCampaign>('/campaigns', body),
  update: (id: string, body: Partial<CampaignInput>) => api.patch<AdCampaign>(`/campaigns/${id}`, body),
  setStatus: (id: string, status: 'draft' | 'active' | 'paused') =>
    api.post<AdCampaign>(`/campaigns/${id}/status`, { status }),
  deleteDraft: (id: string) => api.delete<void>(`/campaigns/${id}`),

  stats: () => api.get<CampaignStats[]>('/analytics/campaigns'),
  insights: (id: string) => api.get<CampaignInsights>(`/analytics/campaigns/${id}`),

  assets: () => api.get<ApiAsset[]>('/assets'),
  addYouTube: (url: string, durationSeconds?: number) =>
    api.post<ApiAsset>('/assets/youtube', { url, duration_seconds: durationSeconds }),
  uploadImage: (file: File) => {
    const form = new FormData();
    form.append('file', file);
    return api.post<ApiAsset>('/assets/upload', form);
  },
};
