import { isKenyanPhone } from '../lib/phone';
import React, { useState } from 'react';
import { X, Sparkles, ShieldCheck, Check, ArrowRight, User, Mail, Lock, Key, AlertCircle } from 'lucide-react';
import { PACKAGE_TIERS } from '../data/content';
import { useAuth } from '../context/AuthContext';

interface AuthModalProps {
  isOpen: boolean;
  mode: 'login' | 'register';
  defaultTier?: 'starter' | 'growth' | 'pro';
  resetToken?: string | null;
  onResetComplete?: () => void;
  onClose: () => void;
  onSuccess: (email: string, tier: string) => void;
}

export const AuthModal: React.FC<AuthModalProps> = ({
  isOpen,
  mode: initialMode,
  defaultTier = 'growth',
  resetToken,
  onResetComplete,
  onClose,
  onSuccess,
}) => {
  const { login, register, resendVerification, forgotPassword, resetPassword } = useAuth();
  const [mode, setMode] = useState<'login' | 'register'>(initialMode);
  const [selectedTier, setSelectedTier] = useState<'starter' | 'growth' | 'pro'>(defaultTier);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [phone, setPhone] = useState('');
  const [referralCode, setReferralCode] = useState(() => new URLSearchParams(window.location.search).get('ref') ?? '');
  const [agreeTerms, setAgreeTerms] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [successNotice, setSuccessNotice] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  // Set after sign-up (or a blocked login): the address we are waiting on the user to confirm.
  const [awaitingEmail, setAwaitingEmail] = useState<string | null>(null);
  const [needsVerification, setNeedsVerification] = useState(false);
  const [resendNote, setResendNote] = useState<string | null>(null);
  // Forgot password flow
  const [forgotMode, setForgotMode] = useState<'idle' | 'email' | 'sent' | 'reset'>('idle');
  const [forgotEmail, setForgotEmail] = useState('');
  const [forgotSubmitting, setForgotSubmitting] = useState(false);
  const [forgotNote, setForgotNote] = useState<string | null>(null);
  const [resetPasswordToken, setResetPasswordToken] = useState<string | null>(null);
  const [resetPasswordSubmitting, setResetPasswordSubmitting] = useState(false);
  const [resetPasswordNote, setResetPasswordNote] = useState<string | null>(null);

  // When the modal opens with a reset token (from the password reset email link),
  // go straight to the reset password form with the token pre-filled.
  React.useEffect(() => {
    if (resetToken) {
      setResetPasswordToken(resetToken);
      setForgotMode('reset');
      setMode('login');
    }
  }, [resetToken]);

  // Reset forgot-password state when the modal closes so it doesn't leak into
  // the next open.
  React.useEffect(() => {
    if (!isOpen) {
      setForgotMode('idle');
      setForgotEmail('');
      setForgotNote(null);
      setResetPasswordToken(null);
      setResetPasswordNote(null);
      setPassword('');
    }
  }, [isOpen]);

  if (!isOpen) return null;

  const handleResend = async (address: string) => {
    setResendNote(null);
    const res = await resendVerification(address);
    setResendNote(res.message ?? (res.success ? 'Sent.' : 'Could not resend. Try again shortly.'));
  };

  const handleForgotPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setForgotNote(null);
    setForgotSubmitting(true);
    const res = await forgotPassword(forgotEmail.trim());
    setForgotSubmitting(false);
    if (res.success) {
      setForgotMode('sent');
      setForgotNote(res.message);
    } else {
      setForgotNote(res.message ?? 'Could not send reset link. Try again shortly.');
    }
  };

  const handleResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setResetPasswordNote(null);
    setResetPasswordSubmitting(true);
    if (!resetPasswordToken) {
      setResetPasswordNote('No reset token provided.');
      setResetPasswordSubmitting(false);
      return;
    }
    const res = await resetPassword(resetPasswordToken, password);
    setResetPasswordSubmitting(false);
    if (res.success) {
      setResetPasswordNote(res.message ?? 'Password reset successfully. You can now log in.');
      setForgotMode('sent');
      setPassword('');
      onResetComplete?.();
    } else {
      setResetPasswordNote(res.message ?? 'Could not reset password. Try again shortly.');
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setNeedsVerification(false);
    setResendNote(null);
    if (mode === 'register' && !isKenyanPhone(phone)) {
      setErrorMessage('Enter a valid Kenyan mobile number, e.g. 0712 345 678.');
      return;
    }
    setIsSubmitting(true);
    const result = mode === 'register' ? await register(email, password, phone, referralCode) : await login(email, password);
    setIsSubmitting(false);

    if (!result.success) {
      setErrorMessage(result.message ?? 'Invalid username/email or password.');
      setNeedsVerification(result.code === 'email_not_verified');
      return;
    }

    if (result.pendingVerification) {
      setAwaitingEmail(email.trim());
      return;
    }

    setSuccessNotice(true);
    setTimeout(() => {
      onSuccess(result.user?.email ?? email, selectedTier);
      onClose();
      setSuccessNotice(false);
    }, 1000);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-md animate-fade-in">
      <div className="relative w-full max-w-md rounded-3xl bg-[#131427] border-2 border-[#2b2e54] shadow-2xl p-6 sm:p-8 overflow-hidden text-left">
        {/* Close Button */}
        <button
          onClick={onClose}
          className="absolute top-5 right-5 p-2 rounded-xl text-[#7c83a4] hover:text-white hover:bg-[#1f213d] transition-colors cursor-pointer"
        >
          <X className="w-5 h-5" />
        </button>

        {/* Modal Header */}
        <div className="flex items-center gap-2 mb-2">
          <div className="w-7 h-7 rounded-lg bg-gradient-to-tr from-[#6842f4] to-[#c7b3fe] p-[1.5px] flex items-center justify-center">
            <div className="w-full h-full bg-[#0d0e1c] rounded-[6px] flex items-center justify-center">
              <Sparkles className="w-3.5 h-3.5 text-[#c7b3fe]" />
            </div>
          </div>
          <span className="text-sm font-bold text-white tracking-tight">Rewardly Access Gateway</span>
        </div>

        <h3 className="text-2xl font-extrabold text-white tracking-tight font-display mb-1">
          {mode === 'register' ? 'Create Your Account' : 'Welcome Back'}
        </h3>
        <p className="text-xs text-[#8c93b6] mb-6">
          {mode === 'register'
            ? 'Select an entry package and start earning from verified sponsor interactions.'
            : 'Access your balance, daily tasks, and withdrawal history.'}
        </p>

        {awaitingEmail ? (
          <div className="text-center space-y-4 py-2">
            <div className="mx-auto w-12 h-12 rounded-full bg-[#261f52] border border-[#7d5ef9] flex items-center justify-center">
              <Mail className="w-5 h-5 text-[#c7b3fe]" />
            </div>
            <h4 className="text-lg font-bold text-white">Check your inbox</h4>
            <p className="text-xs text-[#8c93b6]">
              We sent a confirmation link to <span className="text-white font-semibold">{awaitingEmail}</span>. Click it to activate your
              account. The link expires in 48 hours.
            </p>
            <button
              type="button"
              onClick={() => handleResend(awaitingEmail)}
              className="text-xs font-semibold text-[#a589ff] hover:text-white underline cursor-pointer"
            >
              Didn't get it? Resend the link
            </button>
            {resendNote && <p className="text-[11px] text-[#8c93b6]">{resendNote}</p>}
            <button
              type="button"
              onClick={() => { setAwaitingEmail(null); setMode('login'); }}
              className="block mx-auto text-[11px] text-[#61688b] hover:text-white cursor-pointer"
            >
              Back to login
            </button>
          </div>
        ) : (
        <>
        {/* Mode Switch Tabs */}
        <div className="grid grid-cols-2 gap-1 p-1 rounded-xl bg-[#0b0c16] border border-[#212440] mb-6">
          <button
            type="button"
            onClick={() => { setMode('register'); setErrorMessage(null); }}
            className={`py-2 text-xs font-semibold rounded-lg transition-all ${
              mode === 'register'
                ? 'bg-[#25284e] text-white shadow-sm'
                : 'text-[#7e85a6] hover:text-white'
            }`}
          >
            Register
          </button>
          <button
            type="button"
            onClick={() => { setMode('login'); setErrorMessage(null); }}
            className={`py-2 text-xs font-semibold rounded-lg transition-all ${
              mode === 'login'
                ? 'bg-[#25284e] text-white shadow-sm'
                : 'text-[#7e85a6] hover:text-white'
            }`}
          >
            Login
          </button>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === 'register' && (
            <div>
              <label className="text-xs font-semibold text-[#8f96b9] block mb-1.5">
                Select Participation Tier:
              </label>
              <div className="grid grid-cols-3 gap-2">
                {PACKAGE_TIERS.map((tier) => (
                  <button
                    key={tier.id}
                    type="button"
                    onClick={() => setSelectedTier(tier.id)}
                    className={`p-2.5 rounded-xl border text-center transition-all ${
                      selectedTier === tier.id
                        ? 'bg-[#261f52] border-[#7d5ef9] text-white shadow-md'
                        : 'bg-[#0f1021] border-[#222440] text-[#747a9b] hover:text-white'
                    }`}
                  >
                    <span className="text-xs font-bold block">{tier.name}</span>
                    <span className="text-[11px] font-mono text-[#a589ff] block">${tier.price}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          <div>
            <label className="text-xs font-semibold text-[#8f96b9] block mb-1">
              {mode === 'register' ? 'Email Address:' : 'Username or Email Address:'}
            </label>
            <div className="relative">
              <Mail className="w-4 h-4 text-[#5e6587] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type={mode === 'register' ? 'email' : 'text'}
                required
                autoComplete={mode === 'register' ? 'email' : 'username'}
                placeholder={mode === 'register' ? 'you@example.com' : 'username or you@example.com'}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full bg-[#0b0c16] border border-[#242747] rounded-xl py-2.5 pl-9 pr-3 text-white text-xs focus:border-[#7c5cfc] outline-none placeholder:text-[#4d5371]"
              />
            </div>
          </div>

          {mode === 'register' && (
            <div>
              <label className="text-xs font-semibold text-[#8f96b9] block mb-1">Mobile number (M-Pesa):</label>
              <input
                type="tel"
                required
                inputMode="tel"
                autoComplete="tel"
                placeholder="e.g. 0712 345 678"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                className="w-full bg-[#0b0c16] border border-[#242747] rounded-xl py-2.5 px-3 text-white text-xs font-mono focus:border-[#7c5cfc] outline-none placeholder:text-[#4d5371]"
              />
              <span className="text-[10px] text-[#6a7194] block mt-1">Required. Used to pre-fill your deposits and as the only number M-Pesa withdrawals are paid to.</span>
            </div>
          )}

          <div>
            <label className="text-xs font-semibold text-[#8f96b9] block mb-1">
              Password:
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-[#5e6587] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="password"
                required
                autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
                minLength={mode === 'register' ? 8 : undefined}
                placeholder="••••••••••••"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full bg-[#0b0c16] border border-[#242747] rounded-xl py-2.5 pl-9 pr-3 text-white text-xs focus:border-[#7c5cfc] outline-none placeholder:text-[#4d5371]"
              />
            </div>
          </div>

          {mode === 'register' && (
            <div>
              <label className="text-xs font-semibold text-[#8f96b9] block mb-1">
                Referral Code (Optional):
              </label>
              <input
                type="text"
                placeholder="e.g. 9F3A1C07BE"
                value={referralCode}
                onChange={(e) => setReferralCode(e.target.value)}
                className="w-full bg-[#0b0c16] border border-[#242747] rounded-xl py-2 px-3 text-white text-xs font-mono focus:border-[#7c5cfc] outline-none placeholder:text-[#4d5371]"
              />
            </div>
          )}

          {mode === 'register' && (
            <label className="flex items-start gap-2 text-xs text-[#7e85a6] cursor-pointer pt-1">
              <input
                type="checkbox"
                checked={agreeTerms}
                onChange={(e) => setAgreeTerms(e.target.checked)}
                className="rounded mt-0.5 border-[#32365e] bg-[#0b0c16]"
              />
              <span>
                I agree to the Terms of Service & acknowledge that rewards depend on verified ad interactions with no guaranteed returns.
              </span>
            </label>
          )}

          {errorMessage && (
            <div className="flex items-center gap-2 text-xs text-red-300 bg-red-500/10 border border-red-500/30 rounded-xl px-3 py-2.5">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{errorMessage}</span>
            </div>
          )}

          {needsVerification && (
            <div className="text-xs text-[#8c93b6]">
              <button type="button" onClick={() => handleResend(email.trim())} className="font-semibold text-[#a589ff] hover:text-white underline cursor-pointer">
                Resend the confirmation link
              </button>
              {resendNote && <span className="block mt-1 text-[11px]">{resendNote}</span>}
            </div>
          )}

          <button
            type="submit"
            disabled={isSubmitting || (mode === 'register' && !agreeTerms)}
            className="w-full py-3.5 rounded-full bg-gradient-to-r from-[#6b45f6] to-[#916eff] hover:from-[#7651fc] hover:to-[#9f80ff] text-white text-xs font-bold tracking-wide transition-all shadow-lg shadow-[#734eff]/30 flex items-center justify-center gap-2 cursor-pointer disabled:opacity-50"
          >
            {isSubmitting ? (
              <span>Authenticating...</span>
            ) : successNotice ? (
              <span className="flex items-center gap-1.5 text-white">
                <Check className="w-4 h-4" /> Success! Redirecting...
              </span>
            ) : (
              <>
                <span>{mode === 'register' ? `Register & Access Dashboard` : 'Login to Dashboard'}</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </>
            )}
          </button>

          {forgotMode === 'idle' && (
            <button
              type="button"
              onClick={() => { setMode('login'); setForgotMode('email'); }}
              className="text-[11px] text-[#a589ff] hover:text-white underline cursor-pointer mt-2"
            >
              Forgot your password?
            </button>
          )}

          {mode === 'login' && forgotMode === 'email' && (
            <div className="space-y-3 mt-3">
              <label className="text-xs font-semibold text-[#8f96b9] block mb-1">
                Email Address:
              </label>
              <div className="relative">
                <Mail className="w-4 h-4 text-[#5e6587] absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="email"
                  required
                  autoComplete="email"
                  placeholder="you@example.com"
                  value={forgotEmail}
                  onChange={(e) => setForgotEmail(e.target.value)}
                  className="w-full bg-[#0b0c16] border border-[#242747] rounded-xl py-2.5 pl-9 pr-3 text-white text-xs focus:border-[#7c5cfc] outline-none placeholder:text-[#4d5371]"
                />
              </div>
              {forgotNote && (
                <div className={`text-xs rounded-xl px-3 py-2 ${forgotMode === 'sent' ? 'text-[#4ade80] bg-[#4ade80]/10 border-[#4ade80]/30' : 'text-red-300 bg-red-500/10 border border-red-500/30'}`}>
                  {forgotNote}
                </div>
              )}
              <button
                type="button"
                onClick={handleForgotPassword}
                disabled={forgotSubmitting}
                className="w-full py-2.5 rounded-xl bg-[#1c1e36] border border-[#242747] text-[#7e85a6] text-xs font-semibold hover:bg-[#25284e] hover:text-white transition-all disabled:opacity-50"
              >
                {forgotSubmitting ? 'Sending...' : 'Send reset link'}
              </button>
              <button
                type="button"
                onClick={() => setForgotMode('idle')}
                className="text-[11px] text-[#61688b] hover:text-white underline cursor-pointer mt-1"
              >
                Back to login
              </button>
            </div>
          )}

          {mode === 'login' && forgotMode === 'reset' && (
            <div className="space-y-3 mt-3">
              <h4 className="text-xs font-semibold text-white">Reset Password</h4>
              <label className="text-xs font-semibold text-[#8f96b9] block mb-1">
                New Password:
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-[#5e6587] absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="password"
                  required
                  autoComplete="new-password"
                  minLength={8}
                  placeholder="••••••••"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full bg-[#0b0c16] border border-[#242747] rounded-xl py-2.5 pl-9 pr-3 text-white text-xs focus:border-[#7c5cfc] outline-none placeholder:text-[#4d5371]"
                />
              </div>
              {resetPasswordNote && (
                <div className={`text-xs rounded-xl px-3 py-2 ${resetPasswordNote.includes('successfully') ? 'text-[#4ade80] bg-[#4ade80]/10 border-[#4ade80]/30' : 'text-red-300 bg-red-500/10 border border-red-500/30'}`}>
                  {resetPasswordNote}
                </div>
              )}
              <button
                type="button"
                onClick={handleResetPassword}
                disabled={resetPasswordSubmitting}
                className="w-full py-2.5 rounded-xl bg-[#1c1e36] border border-[#242747] text-[#7e85a6] text-xs font-semibold hover:bg-[#25284e] hover:text-white transition-all disabled:opacity-50"
              >
                {resetPasswordSubmitting ? 'Resetting...' : 'Reset Password'}
              </button>
              <button
                type="button"
                onClick={() => setForgotMode('idle')}
                className="text-[11px] text-[#61688b] hover:text-white underline cursor-pointer mt-1"
              >
                Back to login
              </button>
            </div>
          )}
        </form>

        <div className="mt-4 pt-4 border-t border-[#1c1e36] flex items-center justify-end">
          <span className="text-[11px] text-[#61688b]">256-bit TLS Encrypted</span>
        </div>
        </>
        )}
      </div>
    </div>
  );
};
