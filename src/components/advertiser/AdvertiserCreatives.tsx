import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ApiAsset } from '../../lib/api';
import { advertiserApi } from '../../lib/advertiserApi';
import { Badge, Btn, Card, Field, errMsg, inputCls } from '../admin/ui';

type Notify = (msg: string, error?: boolean) => void;

const tone = (s: string) => (s === 'ready' ? 'green' : s === 'failed' ? 'red' : 'amber');

export const AdvertiserCreatives: React.FC<{ notify: Notify }> = ({ notify }) => {
  const [assets, setAssets] = useState<ApiAsset[]>([]);
  const [loading, setLoading] = useState(true);
  const [url, setUrl] = useState('');
  const [duration, setDuration] = useState('');
  const [busy, setBusy] = useState(false);
  const [playing, setPlaying] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(
    () =>
      advertiserApi
        .assets()
        .then(setAssets)
        .catch((e) => notify(errMsg(e), true))
        .finally(() => setLoading(false)),
    [],
  );
  useEffect(() => {
    load();
  }, [load]);

  // Image creatives are processed in the background; refresh until they settle.
  const processing = assets.some((a) => a.status === 'uploaded' || a.status === 'processing');
  useEffect(() => {
    if (!processing) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [processing, load]);

  const addYouTube = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await advertiserApi.addYouTube(url.trim(), duration ? Number(duration) : undefined);
      notify('YouTube video added.');
      setUrl('');
      setDuration('');
      await load();
    } catch (err) {
      notify(errMsg(err), true);
    } finally {
      setBusy(false);
    }
  };

  const upload = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    try {
      await advertiserApi.uploadImage(file);
      notify('Image uploaded. Processing…');
      await load();
    } catch (err) {
      notify(errMsg(err), true);
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  return (
    <div className="space-y-5">
      <Card title="Add a creative">
        <div className="grid lg:grid-cols-2 gap-5">
          <form onSubmit={addYouTube} className="space-y-3">
            <Field label="YouTube video">
              <input className={inputCls} required placeholder="https://www.youtube.com/watch?v=…" value={url} onChange={(e) => setUrl(e.target.value)} />
            </Field>
            <Field label="Video length in seconds (only if asked)">
              <input className={inputCls} type="number" min="1" value={duration} onChange={(e) => setDuration(e.target.value)} />
            </Field>
            <Btn variant="primary" type="submit" disabled={busy || !url.trim()}>
              Add video
            </Btn>
            <p className="text-[10px] text-[#71789c]">The video plays embedded from YouTube; it must allow embedding. Viewers watch up to 30 seconds.</p>
          </form>
          <div className="space-y-3">
            <Field label="Image (JPEG, PNG or WebP)">
              <input
                ref={fileRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                disabled={busy}
                onChange={(e) => upload(e.target.files?.[0])}
                className="block w-full text-xs text-[#aab1d3] file:mr-3 file:px-3 file:py-1.5 file:rounded-xl file:border file:border-[#282b52] file:bg-[#181a33] file:text-xs file:font-bold file:text-[#aab1d3] hover:file:text-white file:cursor-pointer"
              />
            </Field>
            <p className="text-[10px] text-[#71789c]">Video files can't be uploaded; add video ads from YouTube. Images are shown to viewers for the full viewing time.</p>
          </div>
        </div>
      </Card>

      <Card title={`Your creatives (${assets.length})`}>
        {!loading && assets.length === 0 && <p className="py-8 text-center text-xs text-[#71789c]">No creatives yet. Add a YouTube video or an image above.</p>}
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {assets.map((a) => (
            <article key={a.id} className="rounded-2xl bg-[#0b0c1c] border border-[#1f223f] overflow-hidden">
              <div className="aspect-video bg-black flex items-center justify-center">
                {playing === a.id && a.embed_url ? (
                  <iframe className="w-full h-full" src={`${a.embed_url}?rel=0&playsinline=1`} title={a.title ?? 'Creative preview'} allow="encrypted-media; picture-in-picture" allowFullScreen />
                ) : a.thumbnail_url ? (
                  <button onClick={() => a.kind === 'youtube' && setPlaying(a.id)} className={`relative w-full h-full ${a.kind === 'youtube' ? 'cursor-pointer' : 'cursor-default'}`} aria-label={a.kind === 'youtube' ? 'Preview video' : undefined}>
                    <img src={a.thumbnail_url} alt="" loading="lazy" className="w-full h-full object-cover" />
                    {a.kind === 'youtube' && <span className="absolute inset-0 flex items-center justify-center bg-black/30 text-white text-xs font-bold">▶ Preview</span>}
                  </button>
                ) : (
                  <span className="text-[11px] text-[#71789c]">{a.status === 'failed' ? 'Processing failed' : 'Processing…'}</span>
                )}
              </div>
              <div className="p-3 space-y-1.5">
                <h3 className="text-xs font-bold text-white truncate" title={a.title ?? a.original_filename ?? ''}>
                  {a.title ?? a.original_filename ?? a.id.slice(0, 8)}
                </h3>
                <p className="flex items-center gap-2 text-[11px] text-[#71789c]">
                  <Badge tone={tone(a.status)}>{a.status.replace('_', ' ')}</Badge>
                  <span>{a.kind}</span>
                  {a.duration_seconds ? <span className="font-mono">{Math.round(a.duration_seconds)}s</span> : null}
                </p>
                {a.error && <p className="text-[11px] text-red-300">{a.error}</p>}
              </div>
            </article>
          ))}
        </div>
      </Card>
    </div>
  );
};
