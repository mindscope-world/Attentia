import React, { useEffect, useState } from 'react';
import { Users, Copy, Check, MessageCircle, Send } from 'lucide-react';
import { ApiReferrals, referralsApi } from '../../lib/api';
import { useDashboard } from '../../context/DashboardContext';

// Everything on this page comes from the server: who signed up with your code, their package,
// tasks verified today and whether they have deposited. Nothing here is estimated or illustrative.
export const NetworkTab: React.FC = () => {
  const { referralCode, referralLink, setNotification, referralBalance } = useDashboard();

  const [progress, setProgress] = useState<ApiReferrals | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    referralsApi
      .mine()
      .then(setProgress)
      .catch(() => setProgress(null))
      .finally(() => setLoading(false));
  }, []);

  const [copiedLink, setCopiedLink] = useState(false);
  const [copiedCode, setCopiedCode] = useState(false);
  const [filterLevel, setFilterLevel] = useState<'all' | 1 | 2 | 3>('all');

  const copy = (text: string, done: (v: boolean) => void, msg: string) => {
    void navigator.clipboard.writeText(text);
    done(true);
    setNotification(msg);
    setTimeout(() => done(false), 2000);
  };

  const members = (progress?.members ?? []).filter((m) => filterLevel === 'all' || m.level === filterLevel);
  const total = progress?.members.length ?? 0;

  return (
    <div className="space-y-8 animate-fade-in">
      <div>
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#1e173d] border border-[#3f317b] text-[#d1c2ff] text-xs font-semibold uppercase tracking-wider mb-2">
          <Users className="w-3.5 h-3.5 text-[#9a7ffd]" />
          <span>Your network</span>
        </div>
        <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight font-display">Invite friends</h1>
        <p className="text-xs sm:text-sm text-[#8a91b4] mt-1 max-w-2xl">
          Invite friends with your code. Inviting enough friends, and having some of them deposit, unlocks withdrawals.
        </p>
      </div>

      {/* Referral balance: separate from the account balance and paid out by an admin */}
      <div className="rounded-3xl bg-[#121326] border border-[#2b2e55] p-6 shadow-xl flex flex-wrap items-center justify-between gap-4">
        <div>
          <span className="text-xs font-semibold text-[#8a91b4] block">Referral balance</span>
          <span className="text-3xl font-extrabold font-mono text-sky-300">${referralBalance.toFixed(2)}</span>
        </div>
        <p className="text-xs text-[#8a91b4] max-w-md">
          Commission earned when friends you invited activate a package. It is separate from your account balance, and is paid out to you by the Rewardly team using the
          same payment method you deposited with (M-Pesa to your registered phone number, or crypto).
        </p>
      </div>

      {/* Withdrawal unlock progress */}
      {progress && (
        <div className="rounded-3xl bg-[#121326] border border-[#2b2e55] p-6 shadow-xl space-y-4">
          <div>
            <h2 className="text-sm font-bold text-white">Unlock withdrawals with your invites</h2>
            <p className="text-xs text-[#8a91b4] mt-1">
              You need {progress.invites_required} invited friends, and at least {progress.depositors_required} of them must have made a deposit.
            </p>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {[
              { label: 'Friends invited', have: progress.invited, need: progress.invites_required },
              { label: 'Friends who deposited', have: progress.depositors, need: progress.depositors_required },
            ].map((m) => (
              <div key={m.label} className="p-3.5 rounded-xl bg-[#0b0c16] border border-[#1e203b]">
                <span className="text-[11px] text-[#71789c] block">{m.label}</span>
                <span className={`text-xl font-extrabold font-mono ${m.have >= m.need ? 'text-emerald-400' : 'text-white'}`}>
                  {m.have} / {m.need}
                </span>
              </div>
            ))}
            <div className="p-3.5 rounded-xl bg-[#0b0c16] border border-[#1e203b]">
              <span className="text-[11px] text-[#71789c] block">Extended team (levels 2-3)</span>
              <span className="text-xl font-extrabold font-mono text-white">{progress.extended}</span>
            </div>
            <div className="p-3.5 rounded-xl bg-[#0b0c16] border border-[#1e203b]">
              <span className="text-[11px] text-[#71789c] block">Active today</span>
              <span className="text-xl font-extrabold font-mono text-white">
                {progress.active_today} / {total}
              </span>
            </div>
          </div>
        </div>
      )}

      {/* Code and link */}
      <div className="rounded-3xl bg-gradient-to-r from-[#171838] via-[#14152f] to-[#1d173c] border-2 border-[#2f3361] p-6 sm:p-8 shadow-xl space-y-4">
        <span className="text-xs font-bold uppercase tracking-wider text-[#a589ff] block">Your invitation code</span>
        <div className="space-y-2">
          <label className="text-[11px] font-semibold text-[#8a91b4]">Referral link:</label>
          <div className="flex flex-col min-[400px]:flex-row min-[400px]:items-center gap-2">
            <input
              type="text"
              readOnly
              value={referralLink}
              className="min-w-0 flex-1 bg-[#0b0c16] border border-[#26294d] rounded-xl py-2.5 px-3 text-white text-xs font-mono select-all outline-none"
            />
            <button
              onClick={() => copy(referralLink, setCopiedLink, 'Referral link copied to clipboard!')}
              className="py-2.5 px-4 rounded-xl bg-gradient-to-r from-[#6b45f6] to-[#8f6dff] text-white text-xs font-bold flex items-center gap-1.5 cursor-pointer shrink-0"
            >
              {copiedLink ? <Check className="w-4 h-4 text-emerald-300" /> : <Copy className="w-4 h-4" />}
              <span>{copiedLink ? 'Copied' : 'Copy link'}</span>
            </button>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <button
            onClick={() => copy(referralCode, setCopiedCode, 'Referral code copied to clipboard!')}
            className="py-2 px-3 rounded-lg bg-[#191b35] hover:bg-[#25284e] text-xs text-white border border-[#2b2e54] flex items-center gap-1.5 cursor-pointer"
          >
            <span className="text-[#848ba8]">Code:</span>
            <strong className="font-mono text-[#a589ff]">{referralCode}</strong>
            {copiedCode ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3 text-[#787f9f]" />}
          </button>
          <a
            href={`https://wa.me/?text=${encodeURIComponent(`Join me on Rewardly: ${referralLink}`)}`}
            target="_blank"
            rel="noopener noreferrer"
            className="py-2 px-3 rounded-lg bg-[#132822] hover:bg-[#1a3830] text-xs text-emerald-400 border border-emerald-900/60 flex items-center gap-1.5"
          >
            <MessageCircle className="w-3.5 h-3.5" />
            <span>WhatsApp</span>
          </a>
          <a
            href={`https://t.me/share/url?url=${encodeURIComponent(referralLink)}&text=${encodeURIComponent('Join me on Rewardly.')}`}
            target="_blank"
            rel="noopener noreferrer"
            className="py-2 px-3 rounded-lg bg-[#122336] hover:bg-[#19324d] text-xs text-sky-400 border border-sky-900/60 flex items-center gap-1.5"
          >
            <Send className="w-3.5 h-3.5" />
            <span>Telegram</span>
          </a>
        </div>
      </div>

      {/* Members */}
      <div className="rounded-3xl bg-[#121326] border border-[#232646] p-6 sm:p-8 shadow-xl space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-bold text-white tracking-tight">Network members</h2>
            <p className="text-xs text-[#7e85a6]">Level 1 signed up with your code; levels 2 and 3 signed up with theirs.</p>
          </div>
          <div className="flex items-center gap-1.5 p-1 rounded-xl bg-[#0b0c16] border border-[#212440] w-fit">
            {(['all', 1, 2, 3] as const).map((lvl) => (
              <button
                key={lvl}
                onClick={() => setFilterLevel(lvl)}
                className={`px-3 py-1 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                  filterLevel === lvl ? 'bg-[#25284e] text-white shadow-sm' : 'text-[#7e85a6] hover:text-white'
                }`}
              >
                {lvl === 'all' ? 'All levels' : `Level ${lvl}`}
              </button>
            ))}
          </div>
        </div>

        {!loading && members.length === 0 ? (
          <p className="py-10 text-center text-sm text-[#71789c]">
            {total === 0 ? 'No one has signed up with your code yet. Share your link to get started.' : 'No members at this level.'}
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#20233f] text-[#71789c] uppercase font-mono text-[10px]">
                  <th className="pb-3">Member</th>
                  <th className="pb-3">Level</th>
                  <th className="pb-3">Package</th>
                  <th className="pb-3">Tasks today</th>
                  <th className="pb-3">Deposit</th>
                  <th className="pb-3">Joined</th>
                  <th className="pb-3 text-right">Today</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1b1e38]">
                {members.map((m, i) => (
                  <tr key={i} className="hover:bg-[#15172c] transition-colors">
                    <td className="py-3.5 font-mono text-white">{m.name}</td>
                    <td className="py-3.5 text-[#a488ff] font-mono font-bold">Level {m.level}</td>
                    <td className="py-3.5 text-[#959cb9]">{m.tier ?? 'No package'}</td>
                    <td className="py-3.5 font-mono text-white">{m.tasks_today}</td>
                    <td className="py-3.5">
                      <span className={m.deposited ? 'text-emerald-400 font-semibold' : 'text-[#71789c]'}>{m.deposited ? 'Deposited' : 'None yet'}</span>
                    </td>
                    <td className="py-3.5 text-[#959cb9]">{new Date(m.joined).toLocaleDateString()}</td>
                    <td className="py-3.5 text-right">
                      <span className={m.tasks_today > 0 ? 'text-emerald-400 font-semibold' : 'text-[#71789c]'}>{m.tasks_today > 0 ? 'Active' : 'Inactive'}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
