/** Kenyan mobile numbers: stored as 2547XXXXXXXX, shown/typed as 07XX XXX XXX. */
export const toLocalPhone = (stored?: string | null) => (stored && stored.startsWith('254') ? `0${stored.slice(3)}` : stored ?? '');

export const normalisePhone = (raw: string): string | null => {
  const m = raw.replace(/[\s-]/g, '').match(/^(?:\+?254|0)([71]\d{8})$/);
  return m ? `254${m[1]}` : null;
};

export const isKenyanPhone = (raw: string) => normalisePhone(raw) !== null;

export type AddressCheck = { ok: boolean; message?: string };

/** First-line check of an Ethereum payout address, mainly to catch the wrong network before submitting.
 *  The server re-validates everything (including the checksum). */
export const checkErc20Address = (raw: string): AddressCheck => {
  const a = raw.replace(/\s/g, '');
  if (!a) return { ok: false };
  if (/^T[1-9A-HJ-NP-Za-km-z]{33}$/.test(a))
    return { ok: false, message: 'This is a TRON (TRC-20) address. We only pay out on Ethereum (ERC-20): use a 0x… address.' };
  if (/^(bc1|[13])[a-zA-HJ-NP-Z0-9]{25,60}$/.test(a))
    return { ok: false, message: 'This is a Bitcoin address. We only pay out USDT on Ethereum (ERC-20): use a 0x… address.' };
  if (!/^0x[0-9a-fA-F]{40}$/.test(a)) return { ok: false, message: 'An Ethereum address is 0x followed by 40 letters/digits (0–9, a–f).' };
  return { ok: true };
};
