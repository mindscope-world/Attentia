import React, { useState } from 'react';
import { Phone } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { ApiError, profileApi } from '../../lib/api';
import { isKenyanPhone } from '../../lib/phone';

/** Blocks the dashboard until the participant has a phone number (it pre-fills payments and is the only M-Pesa payout number). */
export const PhoneRequiredModal: React.FC = () => {
  const { user, setUser } = useAuth();
  const [phone, setPhone] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!user || user.role !== 'participant' || user.phone) return null;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!isKenyanPhone(phone)) {
      setError('Enter a valid Kenyan mobile number, e.g. 0712 345 678.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      setUser(await profileApi.update({ phone }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not save your number.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/80 backdrop-blur-md" role="dialog" aria-modal="true">
      <form onSubmit={submit} className="w-full max-w-sm rounded-3xl bg-[#131427] border-2 border-[#2b2e54] shadow-2xl p-6 space-y-4">
        <div className="flex items-center gap-2 text-white font-bold">
          <Phone className="w-4 h-4 text-[#a488ff]" /> Add your phone number
        </div>
        <p className="text-xs text-[#8f96b9]">
          A mobile number is required on every account. We use it to pre-fill your deposits, and M-Pesa withdrawals are only paid to this number.
        </p>
        <input
          autoFocus
          type="tel"
          inputMode="tel"
          required
          placeholder="e.g. 0712 345 678"
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
          className="w-full bg-[#0b0c16] border border-[#242747] rounded-xl py-2.5 px-3 text-white text-sm font-mono focus:border-[#7c5cfc] outline-none"
        />
        {error && <p role="alert" className="text-xs text-rose-300">{error}</p>}
        <button
          type="submit"
          disabled={busy}
          className="w-full py-3 rounded-full bg-gradient-to-r from-[#6b45f6] to-[#8f6dff] text-white text-xs font-bold cursor-pointer disabled:opacity-50"
        >
          {busy ? 'Saving…' : 'Save and continue'}
        </button>
      </form>
    </div>
  );
};
