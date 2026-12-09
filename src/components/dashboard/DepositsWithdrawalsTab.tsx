import React, { useEffect, useRef, useState } from 'react';
import { 
  ArrowUpCircle, 
  ArrowDownCircle, 
  Copy, 
  Check, 
  QrCode, 
  ExternalLink, 
  AlertTriangle, 
  RefreshCw, 
  Clock, 
  ShieldCheck, 
  CheckCircle2, 
  ArrowRight,
  ListOrdered
} from 'lucide-react';
import { useDashboard } from '../../context/DashboardContext';
import { useAuth } from '../../context/AuthContext';
import { useSearchParams } from 'react-router';
import { ApiDeposit, ApiEligibility, ApiMpesaInfo, ApiNetwork, packagesApi, paymentsApi } from '../../lib/api';
import { checkErc20Address, toLocalPhone } from '../../lib/phone';

export const DepositsWithdrawalsTab: React.FC = () => {
  const { 
    userProfile, 
    availableBalance, 
    withdrawals, 
    deposits, 
    requestWithdrawal, 
    packages,
    pendingDeposit: openDeposit,
    createDeposit,
    simulateDeposit,
    setActiveTab,
    canSimulateDeposits,
    minWithdrawal,
    withdrawalFeeRate: feeRate,
    depositFeeRate,
    hasActivePackage,
    refresh,
    setNotification,
  } = useDashboard();

  const [mpesa, setMpesa] = useState<ApiMpesaInfo | null>(null);
  const [mpesaCode, setMpesaCode] = useState('');
  const [mpesaPhone, setMpesaPhone] = useState('');
  useEffect(() => {
    paymentsApi.mpesaInfo().then(setMpesa).catch(() => setMpesa(null));
  }, []);
  const kesRate = mpesa ? Number(mpesa.kes_per_usd) : 0;
  const kes = (usd: number) => `KES ${Math.round(usd * kesRate).toLocaleString()}`;

  // `?view=deposit` (e.g. from "Upgrade Tier") opens the Deposit / Upgrade page directly.
  const [searchParams, setSearchParams] = useSearchParams();
  const [subTab, setSubTab] = useState<'withdraw' | 'deposit' | 'ledger'>(
    searchParams.get('view') === 'deposit' ? 'deposit' : 'withdraw',
  );
  useEffect(() => {
    if (searchParams.get('view') === 'deposit') {
      setSubTab('deposit');
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  // Withdrawal form state
  const [withdrawAmount, setWithdrawAmount] = useState<string>('');
  const [withdrawNetwork, setWithdrawNetwork] = useState<ApiNetwork>('MPESA');
  const [withdrawAddress, setWithdrawAddress] = useState<string>('');
  const [feedbackMsg, setFeedbackMsg] = useState<{ type: 'error' | 'success'; text: string } | null>(null);
  const [submittingWithdrawal, setSubmittingWithdrawal] = useState(false);

  // Deposit state
  const [depositPackageId, setDepositPackageId] = useState<string>('');
  const [depositNetwork, setDepositNetwork] = useState<ApiNetwork>('MPESA');
  const [copiedAddress, setCopiedAddress] = useState<boolean>(false);
  const [showQr, setShowQr] = useState<boolean>(false);
  const [depositBusy, setDepositBusy] = useState<boolean>(false);
  const [depositError, setDepositError] = useState<string | null>(null);

  // Crypto is offered to every package for deposits and withdrawals; the demo account is M-Pesa only.
  // The deposit the user just marked as paid stays on screen for this visit only; after a reload
  // they get the package/payment-method choice again.
  const [claimedDeposit, setClaimedDeposit] = useState<ApiDeposit | null>(null);
  const pendingDeposit = openDeposit ?? claimedDeposit;

  const { user } = useAuth();
  const myPhone = toLocalPhone(user?.phone);

  // Why withdrawals are (not) allowed right now, straight from the server's rules.
  const [eligibility, setEligibility] = useState<ApiEligibility | null>(null);
  const [confirmNetwork, setConfirmNetwork] = useState(false);
  useEffect(() => {
    paymentsApi.eligibility().then(setEligibility).catch(() => setEligibility(null));
  }, [withdrawals.length, availableBalance, hasActivePackage]);
  const isDemoUser = user?.username === 'demo';
  const cryptoWithdrawAllowed = true; // USDT payouts are open to every account
  const selectedPackage = packages.find((p) => p.id === depositPackageId);
  const cryptoDepositAllowed = true; // USDT via the Paymento checkout, open to every account

  useEffect(() => {
    if (!cryptoWithdrawAllowed && withdrawNetwork !== 'MPESA') {
      setWithdrawNetwork('MPESA');
      setWithdrawAddress('');
    }
  }, [cryptoWithdrawAllowed, withdrawNetwork]);

  useEffect(() => {
    if (!cryptoDepositAllowed && depositNetwork !== 'MPESA') setDepositNetwork('MPESA');
  }, [cryptoDepositAllowed, depositNetwork]);

  // Default to the package the participant already has, else the first one on offer.
  useEffect(() => {
    if (!depositPackageId && packages.length) {
      setDepositPackageId((packages.find((p) => p.code === userProfile.tier) ?? packages[0]).id);
    }
  }, [packages, userProfile.tier, depositPackageId]);

  // The server confirms deposits in the background; keep the open deposit fresh.
  useEffect(() => {
    if (!pendingDeposit) return;
    const t = setInterval(() => void refresh(), pendingDeposit.network === 'CRYPTO' ? 5000 : 15000);
    return () => clearInterval(t);
  }, [pendingDeposit?.id, pendingDeposit?.network, refresh]);

  const walletFor = (net: ApiNetwork) =>
    net === 'ERC-20' ? userProfile.walletWhitelist.erc20 : '';

  const calculateFee = () => {
    const val = parseFloat(withdrawAmount) || 0;
    return (val * feeRate).toFixed(2);
  };

  const calculateNet = () => {
    const val = parseFloat(withdrawAmount) || 0;
    const fee = parseFloat(calculateFee());
    return Math.max(0, val - fee).toFixed(2);
  };

  const handleChangeMethod = async () => {
    if (!pendingDeposit) return;
    setDepositBusy(true);
    setDepositError(null);
    try {
      await paymentsApi.cancelDeposit(pendingDeposit.id);
      setClaimedDeposit(null);
      await refresh();
    } catch (e) {
      setDepositError(e instanceof Error ? e.message : 'Could not cancel this payment.');
    } finally {
      setDepositBusy(false);
    }
  };

  const changeMethodButton = (
    <button
      type="button"
      onClick={handleChangeMethod}
      disabled={depositBusy}
      className="text-[11px] font-semibold text-[#a488ff] hover:text-white underline underline-offset-2 cursor-pointer disabled:opacity-50"
    >
      ← Change payment method
    </button>
  );

  const handleCopy = () => {
    if (!pendingDeposit) return;
    navigator.clipboard.writeText(pendingDeposit.address);
    setCopiedAddress(true);
    setTimeout(() => setCopiedAddress(false), 2000);
  };

  const handleNetworkChange = (net: ApiNetwork) => {
    setWithdrawNetwork(net);
    setWithdrawAddress(net === 'MPESA' ? myPhone : walletFor(net));
    setConfirmNetwork(false);
  };

  // M-Pesa payouts always go to the registered number: keep the field filled with it.
  useEffect(() => {
    if (withdrawNetwork === 'MPESA' && myPhone) setWithdrawAddress(myPhone);
  }, [withdrawNetwork, myPhone]);
  // The M-Pesa payer number on a deposit defaults to the registered one.
  useEffect(() => {
    if (myPhone) setMpesaPhone((p) => p || myPhone);
  }, [myPhone]);

  const addressCheck = withdrawNetwork === 'ERC-20' ? checkErc20Address(withdrawAddress) : { ok: true as boolean, message: undefined as string | undefined };
  const withdrawBlocked = !!eligibility && !eligibility.allowed;

  const handleSubmitWithdrawal = async (e: React.FormEvent) => {
    e.preventDefault();
    setFeedbackMsg(null);
    setSubmittingWithdrawal(true);
    const res = await requestWithdrawal(parseFloat(withdrawAmount) || 0, withdrawNetwork, withdrawAddress);
    setSubmittingWithdrawal(false);
    setFeedbackMsg({ type: res.success ? 'success' : 'error', text: res.message });
    if (res.success) {
      setWithdrawAmount('');
      setConfirmNetwork(false);
    }
  };

  // Paymento's page can't be framed, so it opens in a centred popup while this page stays put.
  const checkoutPopup = useRef<Window | null>(null);
  const openCheckoutPopup = (url?: string) => {
    const w = 460, h = 760;
    const left = Math.max(0, window.screenX + (window.outerWidth - w) / 2);
    const top = Math.max(0, window.screenY + (window.outerHeight - h) / 2);
    if (checkoutPopup.current && !checkoutPopup.current.closed) {
      if (url) checkoutPopup.current.location.href = url;
      checkoutPopup.current.focus();
      return;
    }
    checkoutPopup.current = window.open(url ?? 'about:blank', 'attentia-crypto-checkout', `popup=yes,width=${w},height=${h},left=${left},top=${top}`);
  };

  // Close the popup once the deposit is no longer waiting (confirmed, cancelled or expired).
  useEffect(() => {
    if (!pendingDeposit && checkoutPopup.current) {
      if (!checkoutPopup.current.closed) checkoutPopup.current.close();
      checkoutPopup.current = null;
    }
  }, [pendingDeposit]);

  // Test accounts can take a package without paying (the server enforces who and never in production).
  const [instantAccess, setInstantAccess] = useState(false);
  useEffect(() => {
    packagesApi.instantAccess().then((r) => setInstantAccess(r.enabled)).catch(() => setInstantAccess(false));
  }, []);
  const handleInstantActivate = async () => {
    setDepositBusy(true);
    setDepositError(null);
    try {
      await packagesApi.activatePackage(depositPackageId);
      await refresh();
      setNotification('Package activated. You can start earning now.');
    } catch (e) {
      setDepositError(e instanceof Error ? e.message : 'Could not activate the package.');
    } finally {
      setDepositBusy(false);
    }
  };

  const handleCreateDeposit = async () => {
    setDepositBusy(true);
    setDepositError(null);
    // Open synchronously (inside the click) or browsers block it; it is pointed at the checkout below.
    if (depositNetwork === 'CRYPTO') openCheckoutPopup();
    try {
      const d = await createDeposit(depositPackageId, depositNetwork);
      if (depositNetwork === 'CRYPTO' && d.payment_url) openCheckoutPopup(d.payment_url);
    } catch (e) {
      checkoutPopup.current?.close();
      checkoutPopup.current = null;
      setDepositError(e instanceof Error ? e.message : 'Could not create a deposit address.');
    } finally {
      setDepositBusy(false);
    }
  };

  const handleSimulateDeposit = async () => {
    if (!pendingDeposit) return;
    setDepositBusy(true);
    setDepositError(null);
    try {
      await simulateDeposit(pendingDeposit);
    } catch (e) {
      setDepositError(e instanceof Error ? e.message : 'Simulation is not available here.');
    } finally {
      setDepositBusy(false);
    }
  };

  return (
    <div className="space-y-8 animate-fade-in">
      {/* Top Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight font-display">
            Treasury & Settlements
          </h1>
          <p className="text-xs sm:text-sm text-[#8a91b4] mt-1">
            Deposit crypto to configure package quotas or request on-chain settlement to your whitelisted address.
          </p>
        </div>

        {/* Subtab Toggle Buttons */}
        <div className="flex items-center gap-1.5 p-1 rounded-2xl bg-[#121326] border border-[#242749] w-fit">
          <button
            onClick={() => setSubTab('withdraw')}
            className={`flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer ${
              subTab === 'withdraw'
                ? 'bg-gradient-to-r from-[#6b45f6] to-[#8f6dff] text-white shadow-md'
                : 'text-[#7e85a6] hover:text-white'
            }`}
          >
            <ArrowUpCircle className="w-3.5 h-3.5" />
            <span>Withdraw</span>
          </button>
          <button
            onClick={() => setSubTab('deposit')}
            className={`flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer ${
              subTab === 'deposit'
                ? 'bg-gradient-to-r from-[#6b45f6] to-[#8f6dff] text-white shadow-md'
                : 'text-[#7e85a6] hover:text-white'
            }`}
          >
            <ArrowDownCircle className="w-3.5 h-3.5" />
            <span>Deposit / Upgrade</span>
          </button>
          <button
            onClick={() => setSubTab('ledger')}
            className={`flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer ${
              subTab === 'ledger'
                ? 'bg-[#25284e] text-white border border-[#484f88]'
                : 'text-[#7e85a6] hover:text-white'
            }`}
          >
            <ListOrdered className="w-3.5 h-3.5" />
            <span>Ledger</span>
          </button>
        </div>
      </div>

      {/* Subtab 1: Withdraw Funds */}
      {subTab === 'withdraw' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
          {/* Left: Withdrawal Form (7 cols) */}
          <div className="lg:col-span-7 rounded-3xl bg-[#121326] border border-[#262a4d] p-6 sm:p-8 shadow-xl">
            <div className="flex items-center justify-between pb-4 border-b border-[#20233e] mb-6">
              <div>
                <span className="text-xs font-bold uppercase tracking-wider text-white block">
                  Request Settlement
                </span>
                <span className="text-[11px] text-[#71789c]">
                  Minimum threshold: ${minWithdrawal.toFixed(2)} USDT
                </span>
              </div>
              <div className="text-right">
                <span className="text-[11px] text-[#787f9f] block">Available to Withdraw:</span>
                <span className="text-lg font-extrabold text-emerald-400 font-mono">
                  ${availableBalance.toFixed(2)}
                </span>
              </div>
            </div>

            {withdrawBlocked && (
              <div role="alert" className="p-4 rounded-2xl bg-amber-950/30 border border-amber-800/50 text-xs text-amber-200 space-y-1.5">
                <strong className="block text-amber-300">You can't withdraw yet:</strong>
                <ul className="list-disc pl-4 space-y-0.5">
                  {eligibility!.reasons.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
                <div className="flex gap-2 pt-1">
                  {!hasActivePackage && (
                    <button type="button" onClick={() => setSubTab('deposit')} className="px-3 py-1.5 rounded-lg bg-amber-900/50 border border-amber-700/50 font-bold cursor-pointer">
                      Choose a package
                    </button>
                  )}
                  {eligibility!.reasons.some((r) => r.startsWith('Invite') || r.startsWith('At least')) && (
                    <button type="button" onClick={() => setActiveTab('network')} className="px-3 py-1.5 rounded-lg bg-amber-900/50 border border-amber-700/50 font-bold cursor-pointer">
                      Invite friends
                    </button>
                  )}
                  {hasActivePackage && (
                    <button type="button" onClick={() => setActiveTab('tasks')} className="px-3 py-1.5 rounded-lg bg-amber-900/50 border border-amber-700/50 font-bold cursor-pointer">
                      Watch ads
                    </button>
                  )}
                </div>
              </div>
            )}

            <form onSubmit={handleSubmitWithdrawal} className="space-y-4">
              {/* Amount */}
              <div>
                <label className="text-xs font-semibold text-[#8f96b9] block mb-1.5">
                  Withdrawal Amount (USDT):
                </label>
                <div className="relative">
                  <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-white font-bold">$</span>
                  <input
                    type="number"
                    step="0.01"
                    min={minWithdrawal}
                    required
                    value={withdrawAmount}
                    onChange={(e) => setWithdrawAmount(e.target.value)}
                    className="w-full bg-[#0b0c16] border border-[#242747] rounded-xl py-2.5 pl-8 pr-16 text-white text-sm font-mono focus:border-[#7c5cfc] outline-none"
                    placeholder="0.00"
                  />
                  <button
                    type="button"
                    onClick={() => setWithdrawAmount(availableBalance.toFixed(2))}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-[10px] font-bold text-[#a48aff] bg-[#1e1a3d] hover:bg-[#2c2459] px-2.5 py-1 rounded transition-colors"
                  >
                    MAX
                  </button>
                </div>
              </div>

              {/* Network */}
              <div>
                <label className="text-xs font-semibold text-[#8f96b9] block mb-1.5">
                  Select Payout Blockchain Network:
                </label>
                <div className="grid grid-cols-2 gap-2">
                  {[
                    { id: 'MPESA', label: 'M-Pesa (KES)', sub: 'Admin approval' },
                    { id: 'ERC-20', label: 'Crypto (USDT)', sub: 'Ethereum ERC-20 · admin approval' },
                  ].filter((net) => net.id === 'MPESA' || cryptoWithdrawAllowed).map((net) => (
                    <button
                      key={net.id}
                      type="button"
                      onClick={() => handleNetworkChange(net.id as ApiNetwork)}
                      className={`p-2.5 rounded-xl border text-left transition-all cursor-pointer ${
                        withdrawNetwork === net.id
                          ? 'bg-[#251f50] border-[#7d5efc] text-white shadow-md'
                          : 'bg-[#0e0f1e] border-[#1f223d] text-[#71789c] hover:text-white'
                      }`}
                    >
                      <span className="text-xs font-bold block">{net.label}</span>
                      <span className="text-[10px] text-[#a488ff] block">{net.sub}</span>
                    </button>
                  ))}
                </div>
              </div>

              {/* Destination Address */}
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label className="text-xs font-semibold text-[#8f96b9]">
                    {withdrawNetwork === 'MPESA' ? 'M-Pesa phone number:' : `Destination ${withdrawNetwork} Address:`}
                  </label>
                  {withdrawAddress && withdrawAddress === walletFor(withdrawNetwork) && (
                    <span className="text-[10px] text-emerald-400 flex items-center gap-1">
                      <ShieldCheck className="w-3 h-3" /> Saved address
                    </span>
                  )}
                </div>
                <input
                  type="text"
                  required
                  readOnly={withdrawNetwork === 'MPESA'}
                  value={withdrawAddress}
                  onChange={(e) => setWithdrawAddress(e.target.value)}
                  className={`w-full bg-[#0b0c16] border rounded-xl py-2.5 px-3 text-white text-xs font-mono outline-none ${
                    withdrawNetwork === 'MPESA' ? 'border-[#242747] opacity-80' : addressCheck.message ? 'border-rose-700 focus:border-rose-500' : 'border-[#242747] focus:border-[#7c5cfc]'
                  }`}
                  placeholder={withdrawNetwork === 'MPESA' ? 'Add your phone number in Settings' : 'Enter your Ethereum (ERC-20) address, 0x…'}
                />
                {withdrawNetwork === 'MPESA' && (
                  <p className="text-[11px] text-[#71789c] mt-1.5">Paid to the number registered on your account. Change it in Settings if needed.</p>
                )}
                {withdrawNetwork !== 'MPESA' && addressCheck.message && (
                  <p role="alert" className="text-[11px] text-rose-300 mt-1.5 flex items-start gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-px" /> {addressCheck.message}
                  </p>
                )}
              </div>

              {withdrawNetwork === 'ERC-20' && (
                <div className="p-3.5 rounded-2xl bg-[#1a1727] border border-[#3f3120] space-y-2.5">
                  <p className="text-xs text-[#b8a792] leading-relaxed">
                    <strong className="text-amber-300">Network check:</strong> we send <strong>USDT on Ethereum (ERC-20) only</strong>. An address from another network
                    (TRON/TRC-20, BNB/BEP-20, Polygon…) or an exchange deposit address that doesn't accept ERC-20 USDT means the funds are lost for good and cannot be recovered.
                  </p>
                  <label className="flex items-start gap-2 text-xs text-[#c8bba6] cursor-pointer">
                    <input type="checkbox" checked={confirmNetwork} onChange={(e) => setConfirmNetwork(e.target.checked)} className="mt-0.5" />
                    <span>I confirm this is my own Ethereum (ERC-20) address and it can receive USDT on Ethereum.</span>
                  </label>
                </div>
              )}

              {/* Fee Breakdown Calculation */}
              <div className="p-4 rounded-2xl bg-[#0b0c16] border border-[#1e213d] text-xs space-y-2">
                <div className="flex justify-between text-[#8288a7]">
                  <span>Platform fee ({(feeRate * 100).toFixed(1)}%):</span>
                  <span className="font-mono text-white">${calculateFee()} {withdrawNetwork === 'MPESA' ? 'USD' : 'USDT'}</span>
                </div>
                <div className="flex justify-between text-[#8288a7]">
                  <span>Network Gas Surcharge:</span>
                  <span className="font-mono text-emerald-400">Sponsored ($0.00)</span>
                </div>
                <div className="flex justify-between font-bold text-white pt-2 border-t border-[#1d203a]">
                  <span>Net Expected Receipt:</span>
                  <span className="font-mono text-emerald-400 text-sm">
                    {withdrawNetwork === 'MPESA' && kesRate ? kes(parseFloat(calculateNet())) : `$${calculateNet()} USDT`}
                  </span>
                </div>
                {withdrawNetwork === 'MPESA' && (
                  <p className="text-[11px] text-amber-300 pt-1">
                    M-Pesa payouts are reviewed by an admin. Your request is sent for approval and the money is sent to this number once approved
                    {kesRate ? ` (rate: 1 USD = KES ${kesRate.toFixed(2)}).` : '.'}
                  </p>
                )}
              </div>

              {hasActivePackage && availableBalance < minWithdrawal && (
                <p className="text-[11px] text-amber-300">
                  {availableBalance <= 0 ? 'Your available balance is $0.00, there is nothing to withdraw yet.' : `You need at least $${minWithdrawal.toFixed(2)} available to withdraw.`}
                </p>
              )}

              {feedbackMsg && (
                <div className={`p-3 rounded-xl text-xs flex items-center gap-2 ${
                  feedbackMsg.type === 'error'
                    ? 'bg-rose-950/50 border border-rose-800 text-rose-300'
                    : 'bg-emerald-950/50 border border-emerald-800 text-emerald-300'
                }`}>
                  {feedbackMsg.type === 'error' ? <AlertTriangle className="w-4 h-4" /> : <CheckCircle2 className="w-4 h-4" />}
                  <span>{feedbackMsg.text}</span>
                </div>
              )}

              <button
                type="submit"
                disabled={submittingWithdrawal || withdrawBlocked || !(parseFloat(withdrawAmount) > 0) || withdrawAddress.trim().length < 9 || !addressCheck.ok || (withdrawNetwork === 'ERC-20' && !confirmNetwork)}
                className="w-full py-3.5 rounded-full bg-gradient-to-r from-[#6b45f6] to-[#8f6dff] hover:from-[#7651fc] hover:to-[#9f80ff] text-white text-xs font-bold tracking-wide transition-all shadow-md shadow-[#734eff]/30 flex items-center justify-center gap-2 cursor-pointer disabled:opacity-50"
              >
                <span>{submittingWithdrawal ? 'Submitting…' : withdrawNetwork === 'MPESA' ? 'Send withdrawal request to admin' : `Request Payout of $${calculateNet()} USDT`}</span>
                <ArrowRight className="w-4 h-4" />
              </button>
            </form>
          </div>

          {/* Right: Active In-Flight Tracking & Conditions (5 cols) */}
          <div className="lg:col-span-5 space-y-6">
            {/* Live Active Withdrawal Card */}
            {withdrawals.length > 0 && withdrawals[0].status === 'verifying' ? (
              <div className="rounded-3xl bg-[#121326] border border-[#2b2e55] p-6 shadow-xl space-y-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-white">
                    Active Settlement Status
                  </span>
                  <span className="text-[10px] font-mono text-amber-300 bg-amber-950/60 px-2 py-0.5 rounded border border-amber-800/40">
                    #{withdrawals[0].id}
                  </span>
                </div>

                <div className="p-3.5 rounded-xl bg-[#0b0c16] border border-[#1e203b] space-y-1">
                  <div className="flex justify-between text-xs">
                    <span className="text-[#7d84a5]">Requested:</span>
                    <span className="font-mono font-bold text-white">${withdrawals[0].amount.toFixed(2)} USDT</span>
                  </div>
                  <div className="flex justify-between text-xs">
                    <span className="text-[#7d84a5]">Target Network:</span>
                    <span className="font-mono text-white">{withdrawals[0].network}</span>
                  </div>
                </div>

                {/* Progress Steps */}
                <div className="space-y-3 pt-2">
                  <div className="flex items-center gap-3 text-xs">
                    <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                    <span className="text-white font-medium">Request submitted</span>
                    <span className="text-[10px] text-[#6b7294] ml-auto">Verified</span>
                  </div>

                  <div className="flex items-center gap-3 text-xs">
                    <RefreshCw className="w-4 h-4 text-sky-400 animate-spin shrink-0" />
                    <span className="text-white font-medium">Automated anti-fraud audit</span>
                    <span className="text-[10px] text-sky-400 ml-auto">In Progress</span>
                  </div>

                  <div className="flex items-center gap-3 text-xs opacity-50">
                    <Clock className="w-4 h-4 text-gray-500 shrink-0" />
                    <span className="text-[#7e85a6]">Validator ledger broadcast</span>
                    <span className="text-[10px] text-[#6b7294] ml-auto">Queued</span>
                  </div>
                </div>
              </div>
            ) : null}

            {/* Platform Rules Summary */}
            <div className="rounded-3xl bg-[#121326] border border-[#232646] p-6 shadow-xl space-y-3">
              <h3 className="text-sm font-bold text-white mb-2">Settlement Policy Guidelines</h3>
              <ul className="space-y-2.5 text-xs text-[#8a91b2] leading-relaxed">
                <li className="flex items-start gap-2">
                  <span className="w-1.5 h-1.5 rounded-full bg-[#7d5efc] mt-1.5 shrink-0" />
                  <span>
                    <strong className="text-white">Batch Windows:</strong> Payout batches execute continuously every 1 to 4 hours.
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <span className="w-1.5 h-1.5 rounded-full bg-[#7d5efc] mt-1.5 shrink-0" />
                  <span>
                    <strong className="text-white">Network Match:</strong> Ensure destination exchange supports direct ERC-20 credits.
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <span className="w-1.5 h-1.5 rounded-full bg-[#7d5efc] mt-1.5 shrink-0" />
                  <span>
                    <strong className="text-white">Zero Hidden Hold:</strong> No rolling reserves or artificial cooling periods are applied to eligible earnings.
                  </span>
                </li>
              </ul>
            </div>
          </div>
        </div>
      )}

      {/* Subtab 2: Deposit / Upgrade */}
      {subTab === 'deposit' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
          {/* Left: Package Selector & Address Generator (7 cols) */}
          <div className="lg:col-span-7 rounded-3xl bg-[#121326] border border-[#262a4d] p-6 sm:p-8 shadow-xl space-y-6">
            <div>
              <span className="text-xs font-bold uppercase tracking-wider text-white block mb-1">
                Activate or Upgrade a Participation Package
              </span>
              <p className="text-xs text-[#7e85a6]">
                Each deposit address is unique to one package purchase. Once the transfer is confirmed, the package and its daily task quota activate automatically.
              </p>
            </div>

            {pendingDeposit && pendingDeposit.network === 'MPESA' ? (
              <div className="p-4 rounded-2xl bg-[#0b0c16] border border-[#212440] space-y-3">
                <span className="text-xs font-semibold text-[#888fae] block">
                  Send exactly {kesRate ? kes(Number(pendingDeposit.expected_amount)) : `$${Number(pendingDeposit.expected_amount).toFixed(2)}`} via M-Pesa
                </span>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                  <div className="p-3 bg-[#0f2a1c] rounded-xl border border-emerald-500/60">
                    <span className="text-sm font-extrabold text-emerald-400 block tracking-wide">Pochi La Biashara</span>
                    <span className="font-mono text-white text-sm select-all">{mpesa?.phone ?? '…'}</span>
                    <span className="text-[10px] text-[#8c94b7] block">{mpesa?.account_name}</span>
                  </div>
                  <div className="p-3 bg-[#141527] rounded-xl border border-[#242747]">
                    <span className="text-[10px] text-[#71789c] block">Put this in the message / reference</span>
                    <span className="font-mono text-white text-sm select-all">{pendingDeposit.address}</span>
                  </div>
                </div>
                <ol className="text-[11px] text-[#8c94b7] list-decimal pl-4 space-y-0.5">
                  <li>M-Pesa menu → Lipa na M-Pesa → <strong className="text-emerald-400">Pochi La Biashara</strong> → enter the number above.</li>
                  <li>Enter the exact KES amount shown.</li>
                  <li>Tap “I've paid”. An admin is notified and verifies the payment. Adding your number and the 10-character code from the SMS (optional) speeds this up.</li>
                </ol>
                {pendingDeposit.status === 'pending' ? (
                  <div className="p-3 rounded-xl bg-amber-950/40 border border-amber-800/40 text-amber-300 text-xs flex items-center gap-2">
                    <Clock className="w-4 h-4 shrink-0" /> Admin notified{pendingDeposit.tx_hash ? ` · code ${pendingDeposit.tx_hash}` : ''}{pendingDeposit.payer_phone ? ` · from +${pendingDeposit.payer_phone}` : ''}. Waiting for an admin to confirm your payment.
                    <button
                      type="button"
                      onClick={() => setClaimedDeposit(null)}
                      className="ml-auto shrink-0 px-3 py-1.5 rounded-lg bg-amber-900/50 hover:bg-amber-800/60 text-amber-200 font-bold cursor-pointer"
                    >
                      Done
                    </button>
                  </div>
                ) : (
                  <form
                    className="flex flex-col sm:flex-row gap-2"
                    onSubmit={async (e) => {
                      e.preventDefault();
                      setDepositBusy(true);
                      setDepositError(null);
                      try {
                        setClaimedDeposit(await paymentsApi.submitMpesaCode(pendingDeposit.id, mpesaCode, mpesaPhone));
                        setMpesaCode('');
                        setMpesaPhone('');
                        await refresh();
                      } catch (err) {
                        setDepositError(err instanceof Error ? err.message : 'Could not submit the code.');
                      } finally {
                        setDepositBusy(false);
                      }
                    }}
                  >
                    <input
                      type="tel"
                      value={mpesaPhone}
                      onChange={(e) => setMpesaPhone(e.target.value)}
                      placeholder="Your M-Pesa number (optional)"
                      className="flex-1 bg-[#0b0c16] border border-[#242747] rounded-xl py-2.5 px-3 text-white text-xs font-mono focus:border-[#7c5cfc] outline-none"
                    />
                    <input
                      value={mpesaCode}
                      onChange={(e) => setMpesaCode(e.target.value.toUpperCase())}
                      maxLength={10}
                      placeholder="M-Pesa code (optional), e.g. SGH7K2L9QX"
                      className="flex-1 bg-[#0b0c16] border border-[#242747] rounded-xl py-2.5 px-3 text-white text-xs font-mono focus:border-[#7c5cfc] outline-none"
                    />
                    <button
                      type="submit"
                      disabled={depositBusy}
                      className="px-5 rounded-xl bg-[#6b45f6] hover:bg-[#7651fc] text-white text-xs font-bold cursor-pointer disabled:opacity-50"
                    >
                      I've paid
                    </button>
                  </form>
                )}
                <p className="text-[11px] text-[#71789c]">Reference expires {new Date(pendingDeposit.expires_at).toLocaleString()}.</p>
                {pendingDeposit.status === 'awaiting_payment' && changeMethodButton}
              </div>
            ) : pendingDeposit && pendingDeposit.network === 'CRYPTO' ? (
              <div className="p-4 rounded-2xl bg-[#0b0c16] border border-[#212440] space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[#888fae]">
                    Pay ${Number(pendingDeposit.expected_amount).toFixed(2)} in USDT on the secure checkout
                  </span>
                  <span className="text-[10px] text-amber-300 font-mono flex items-center gap-1">
                    <RefreshCw className="w-3 h-3 animate-spin" />
                    {pendingDeposit.status === 'pending' ? 'Payment detected, confirming…' : 'Awaiting payment'}
                  </span>
                </div>
                {pendingDeposit.payment_url ? (
                  <button
                    type="button"
                    onClick={() => openCheckoutPopup(pendingDeposit.payment_url!)}
                    className="w-full py-3 rounded-full bg-gradient-to-r from-[#6b45f6] to-[#8f6dff] text-white text-xs font-bold flex items-center justify-center gap-2 cursor-pointer"
                  >
                    <span>{checkoutPopup.current && !checkoutPopup.current.closed ? 'Bring checkout window to front' : 'Open crypto checkout'}</span>
                    <ArrowRight className="w-4 h-4" />
                  </button>
                ) : (
                  <p className="text-xs text-[#9ca3c7]">We've seen your payment. Your package activates automatically once the network confirms it.</p>
                )}
                <p className="text-[11px] text-[#71789c]">
                  This page updates by itself once the payment is confirmed. The checkout link expires {new Date(pendingDeposit.expires_at).toLocaleString()}.
                </p>
                {pendingDeposit.status === 'awaiting_payment' && changeMethodButton}
              </div>
            ) : pendingDeposit ? (
              <div className="p-4 rounded-2xl bg-[#0b0c16] border border-[#212440] space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[#888fae]">
                    Send exactly ${Number(pendingDeposit.expected_amount).toFixed(2)} {pendingDeposit.asset} on {pendingDeposit.network}
                  </span>
                  <span className="text-[10px] text-amber-300 font-mono flex items-center gap-1">
                    <RefreshCw className="w-3 h-3 animate-spin" />
                    {pendingDeposit.status === 'pending'
                      ? `${pendingDeposit.confirmations}/${pendingDeposit.required_confirmations} confirmations`
                      : 'Awaiting payment'}
                  </span>
                </div>
                <div className="font-mono text-xs text-white break-all p-3 bg-[#141527] rounded-xl border border-[#242747] select-all">
                  {pendingDeposit.address}
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={handleCopy}
                    className="flex-1 py-2 px-3 rounded-lg bg-[#1e203c] hover:bg-[#2b2e54] text-xs font-semibold text-white border border-[#31355c] transition-colors flex items-center justify-center gap-2 cursor-pointer"
                  >
                    {copiedAddress ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                    <span>{copiedAddress ? 'Copied to Clipboard!' : 'Copy Deposit Address'}</span>
                  </button>
                </div>
                <p className="text-[11px] text-[#71789c]">
                  This address expires {new Date(pendingDeposit.expires_at).toLocaleString()}. Status refreshes automatically.
                </p>
                {canSimulateDeposits && (
                  <div className="pt-3 border-t border-[#1d203a] flex flex-col sm:flex-row items-center justify-between gap-3">
                    <span className="text-[11px] text-[#71789c]">Development only: pretend the transfer was broadcast.</span>
                    <button
                      type="button"
                      onClick={handleSimulateDeposit}
                      disabled={depositBusy}
                      className="w-full sm:w-auto px-5 py-2.5 rounded-xl bg-[#201c44] hover:bg-[#2e2666] border border-[#48398b] text-xs font-bold text-[#c7b4fd] transition-all cursor-pointer disabled:opacity-60"
                    >
                      {depositBusy ? 'Working…' : `Simulate transfer of $${Number(pendingDeposit.expected_amount).toFixed(2)}`}
                    </button>
                  </div>
                )}
              </div>
            ) : (
              <>
                {/* Package Selection */}
                <div>
                  <label className="text-xs font-semibold text-[#8f96b9] block mb-2">Select package:</label>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    {packages.map((pkg) => (
                      <button
                        key={pkg.id}
                        type="button"
                        onClick={() => setDepositPackageId(pkg.id)}
                        className={`p-3.5 rounded-2xl border text-left transition-all cursor-pointer ${
                          depositPackageId === pkg.id
                            ? 'bg-[#251f50] border-[#7d5efc] text-white shadow-lg'
                            : 'bg-[#0e0f1e] border-[#1f223d] text-[#71789c] hover:text-white'
                        }`}
                      >
                        <span className="text-xs font-bold block">
                          {pkg.name} {pkg.code === userProfile.tier && <span className="text-emerald-400">(current)</span>}
                        </span>
                        <span className="text-base font-extrabold font-mono text-white block my-0.5">${Number(pkg.price).toFixed(0)}</span>
                        <span className="text-[10px] text-[#a488ff] block">{pkg.daily_quota} tasks / day</span>
                      </button>
                    ))}
                  </div>
                </div>

                {/* Price breakdown incl. platform fee */}
                {selectedPackage && (
                  <div className="p-3 rounded-xl bg-[#0e0f1e] border border-[#1f223d] text-xs space-y-1">
                    <div className="flex justify-between text-[#8f96b9]">
                      <span>{selectedPackage.name} package</span>
                      <span className="font-mono text-white">${Number(selectedPackage.price).toFixed(2)}</span>
                    </div>
                    {depositFeeRate > 0 && (
                      <div className="flex justify-between text-[#8f96b9]">
                        <span>Platform fee ({(depositFeeRate * 100).toFixed(1)}%)</span>
                        <span className="font-mono text-white">${(Number(selectedPackage.price) * depositFeeRate).toFixed(2)}</span>
                      </div>
                    )}
                    <div className="flex justify-between font-bold text-white pt-1 border-t border-[#1f223d]">
                      <span>Total to pay</span>
                      <span className="font-mono">${(Number(selectedPackage.price) * (1 + depositFeeRate)).toFixed(2)}</span>
                    </div>
                  </div>
                )}

                {/* Network Selector */}
                <div>
                  <label className="text-xs font-semibold text-[#8f96b9] block mb-2">Select payment method:</label>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                    {([['MPESA', 'KES · Pochi La Biashara'], ['CRYPTO', 'USDT · Pay on secure checkout']] as const).filter(([net]) => net === 'MPESA' || cryptoDepositAllowed).map(([net, sub]) => (
                      <button
                        key={net}
                        type="button"
                        onClick={() => setDepositNetwork(net)}
                        className={`p-2.5 rounded-xl border text-left transition-all cursor-pointer ${
                          depositNetwork === net
                            ? 'bg-[#251f50] border-[#7d5efc] text-white'
                            : 'bg-[#0e0f1e] border-[#1f223d] text-[#71789c] hover:text-white'
                        }`}
                      >
                        <span className="text-xs font-bold block">{net === 'MPESA' ? 'M-Pesa' : 'Crypto (USDT)'}</span>
                        <span className="text-[10px] text-[#a488ff] block">{sub}</span>
                      </button>
                    ))}
                  </div>
                </div>

                {instantAccess && (
                  <button
                    type="button"
                    onClick={handleInstantActivate}
                    disabled={depositBusy || !depositPackageId}
                    className="w-full py-3.5 rounded-full bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold tracking-wide transition-all flex items-center justify-center gap-2 cursor-pointer disabled:opacity-50"
                  >
                    <span>Activate this package now (test account, no payment)</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={handleCreateDeposit}
                  disabled={depositBusy || !depositPackageId}
                  className="w-full py-3.5 rounded-full bg-gradient-to-r from-[#6b45f6] to-[#8f6dff] hover:from-[#7651fc] hover:to-[#9f80ff] text-white text-xs font-bold tracking-wide transition-all shadow-md shadow-[#734eff]/30 flex items-center justify-center gap-2 cursor-pointer disabled:opacity-50"
                >
                  <span>{depositBusy ? 'Generating…' : depositNetwork === 'MPESA' ? 'Get M-Pesa payment details' : 'Continue to crypto checkout'}</span>
                  <ArrowRight className="w-4 h-4" />
                </button>
              </>
            )}

            {depositError && (
              <div role="alert" className="p-3 rounded-xl bg-rose-950/50 border border-rose-800 text-rose-300 text-xs flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                <span>{depositError}</span>
              </div>
            )}
          </div>

          {/* Right: Confirmation Status & Instructions (5 cols) */}
          <div className="lg:col-span-5 space-y-6">
            <div className="rounded-3xl bg-[#121326] border border-[#232646] p-6 shadow-xl space-y-4">
              <h3 className="text-sm font-bold text-white">Blockchain Ingress Flow</h3>
              <div className="space-y-3">
                {[
                  { step: '1', title: 'Transmit from wallet', desc: 'Transfer exact amount to the specified receiving address.' },
                  { step: '2', title: 'Mempool detection', desc: 'Node listeners detect transaction broadcast within 5–15 seconds.' },
                  { step: '3', title: '12 Confirmations', desc: 'Immutable ledger finality achieved across blockchain nodes.' },
                  { step: '4', title: 'Package activated', desc: 'Your daily task quota unlocks automatically once the deposit is confirmed.' },
                ].map((s) => (
                  <div key={s.step} className="flex items-start gap-3 text-xs">
                    <div className="w-6 h-6 rounded-full bg-[#1e1c3c] text-[#a488ff] font-bold flex items-center justify-center shrink-0 border border-[#343063]">
                      {s.step}
                    </div>
                    <div>
                      <span className="font-semibold text-white block">{s.title}</span>
                      <span className="text-[11px] text-[#71789c]">{s.desc}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="p-4 rounded-2xl bg-[#1a1727] border border-[#3f3120] flex items-start gap-3">
              <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
              <p className="text-xs text-[#b8a792] leading-relaxed">
                <strong className="text-amber-300">Network Matching Notice:</strong> On the crypto checkout, pay USDT on the exact network the checkout shows and make sure your wallet or exchange supports it. Sending on a different network (for example TRON/TRC-20 instead of Ethereum ERC-20) can mean permanent loss, and we can't recover it.
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Subtab 3: Ledger History */}
      {subTab === 'ledger' && (
        <div className="rounded-3xl bg-[#121326] border border-[#232646] p-6 sm:p-8 shadow-xl space-y-6">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-base font-bold text-white tracking-tight">
                Historical Treasury Ledger
              </h2>
              <p className="text-xs text-[#7e85a6]">All deposits, package activations, and verified outbound withdrawals</p>
            </div>
            <span className="text-xs font-mono text-[#a488ff]">
              {withdrawals.length + deposits.length} Total Records
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#20233f] text-[#71789c] uppercase font-mono text-[10px]">
                  <th className="pb-3">Type</th>
                  <th className="pb-3">TX / Order ID</th>
                  <th className="pb-3">Network</th>
                  <th className="pb-3">Gross Amount</th>
                  <th className="pb-3">Net Settled</th>
                  <th className="pb-3">Timestamp</th>
                  <th className="pb-3 text-right">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1b1e38]">
                {/* Withdrawals rows */}
                {withdrawals.map((w) => (
                  <tr key={w.id} className="hover:bg-[#15172c] transition-colors">
                    <td className="py-3.5">
                      <span className="px-2 py-0.5 rounded bg-rose-950/60 text-rose-400 border border-rose-800/40 text-[10px] font-bold uppercase">
                        Withdrawal
                      </span>
                    </td>
                    <td className="py-3.5 font-mono text-white font-semibold">#{w.id}</td>
                    <td className="py-3.5 text-[#8c94b7]">{w.network}</td>
                    <td className="py-3.5 font-mono text-white">${w.amount.toFixed(2)}</td>
                    <td className="py-3.5 font-mono text-emerald-400 font-semibold">${w.netAmount.toFixed(2)}</td>
                    <td className="py-3.5 text-[#72799c]">{w.requestedAt}</td>
                    <td className="py-3.5 text-right">
                      <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold capitalize ${
                        w.status === 'completed'
                          ? 'bg-emerald-950/60 text-emerald-400 border border-emerald-800/40'
                          : w.status === 'rejected'
                            ? 'bg-rose-950/60 text-rose-300 border border-rose-800/40'
                            : 'bg-amber-950/60 text-amber-300 border border-amber-800/40'
                      }`}>
                        {w.status === 'verifying' && <RefreshCw className="w-2.5 h-2.5 animate-spin" />}
                        {w.status}
                      </span>
                    </td>
                  </tr>
                ))}

                {/* Deposits rows */}
                {deposits.map((d) => (
                  <tr key={d.id} className="hover:bg-[#15172c] transition-colors">
                    <td className="py-3.5">
                      <span className="px-2 py-0.5 rounded bg-emerald-950/60 text-emerald-400 border border-emerald-800/40 text-[10px] font-bold uppercase">
                        Deposit
                      </span>
                    </td>
                    <td className="py-3.5 font-mono text-white font-semibold">#{d.id}</td>
                    <td className="py-3.5 text-[#8c94b7]">{d.network}</td>
                    <td className="py-3.5 font-mono text-white">${d.amount.toFixed(2)}</td>
                    <td className="py-3.5 font-mono text-emerald-400 font-semibold">${d.amount.toFixed(2)}</td>
                    <td className="py-3.5 text-[#72799c]">{d.timestamp}</td>
                    <td className="py-3.5 text-right">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold capitalize border ${
                        d.status === 'confirmed'
                          ? 'bg-emerald-950/60 text-emerald-400 border-emerald-800/40'
                          : d.status === 'expired' || d.status === 'failed'
                            ? 'bg-rose-950/60 text-rose-300 border-rose-800/40'
                            : 'bg-amber-950/60 text-amber-300 border-amber-800/40'
                      }`}>
                        {d.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
