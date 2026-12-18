'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { ArrowLeft, Camera, CheckCircle2, Compass, ShieldAlert } from 'lucide-react';
import { crashcareService } from '@/services/crashcareService';

export default function MobileWitnessReportPage() {
  const [description, setDescription] = useState('');
  const [category, setCategory] = useState('POSSIBLE_COLLISION');
  const [locDesc, setLocDesc] = useState('');
  const [lat, setLat] = useState('');
  const [lon, setLon] = useState('');
  const [accuracy, setAccuracy] = useState<number | undefined>(undefined);
  const [gpsConsent, setGpsConsent] = useState(false);
  const [photo, setPhoto] = useState<File | null>(null);
  const [locating, setLocating] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{ evidence_id: string; processing_status: string; message: string } | null>(null);

  const handleCaptureGps = () => {
    setError(null);
    if (!gpsConsent) {
      setError('Please check GPS consent before reading device location.');
      return;
    }
    if (typeof navigator === 'undefined' || !navigator.geolocation) {
      setError('Browser geolocation is unavailable on this device.');
      return;
    }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLat(pos.coords.latitude.toFixed(6));
        setLon(pos.coords.longitude.toFixed(6));
        setAccuracy(Math.round(pos.coords.accuracy));
        setLocating(false);
      },
      (err) => {
        setError(`Unable to acquire GPS: ${err.message}`);
        setLocating(false);
      },
      { enableHighAccuracy: true, timeout: 10000 }
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const fd = new FormData();
      fd.append('description', description.trim());
      fd.append('event_category', category);
      fd.append('event_time', new Date().toISOString());
      if (lat.trim() && lon.trim()) {
        fd.append('latitude', lat.trim());
        fd.append('longitude', lon.trim());
        if (accuracy !== undefined) fd.append('location_accuracy', String(accuracy));
      }
      if (locDesc.trim()) fd.append('location_description', locDesc.trim());
      if (photo) fd.append('photo', photo);

      const res = await crashcareService.submitWitnessReport(fd);
      setResult(res);
      setDescription('');
      setPhoto(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to submit witness report');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-ops-canvas text-ops-text p-4 sm:p-6">
      <div className="max-w-lg mx-auto space-y-5">
        <div className="flex items-center justify-between">
          <Link href="/" className="cc-btn-secondary py-1.5 px-3 text-xs">
            <ArrowLeft className="h-3.5 w-3.5" /> Command Centre
          </Link>
          <span className="rounded-full border border-ops-border bg-ops-elevated px-2.5 py-0.5 text-[10px] font-bold uppercase text-amber-500">
            Witness Intake · Unverified Gate
          </span>
        </div>

        <div className="cc-card p-5 space-y-4">
          <div>
            <h1 className="text-xl font-bold">Report Road Incident (Witness)</h1>
            <p className="text-xs text-ops-muted mt-1">
              Submitted reports enter Evidence Intelligence strictly marked <strong className="text-ops-text">UNVERIFIED</strong> for dispatcher corroboration. Never transmits private details publicly.
            </p>
          </div>

          {result && (
            <div className="rounded-xl border border-[#168C83]/50 bg-teal-500/10 p-3.5 text-xs space-y-1">
              <p className="font-bold text-[#168C83] dark:text-teal-300 flex items-center gap-1.5">
                <CheckCircle2 className="h-4 w-4" /> Report Submitted ({result.processing_status})
              </p>
              <p className="font-mono text-ops-text">Evidence ID: {result.evidence_id}</p>
              <p className="text-ops-muted">{result.message}</p>
            </div>
          )}

          {error && (
            <div className="rounded-xl border border-red-400/40 bg-red-500/10 p-3 text-xs text-red-400 flex items-start gap-2">
              <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="wit-cat" className="cc-label">Observed Event Type</label>
              <select
                id="wit-cat"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="cc-input"
              >
                <option value="POSSIBLE_COLLISION">Road Collision / Impact</option>
                <option value="VEHICLE_ROLLOVER">Vehicle Rollover / Pileup</option>
                <option value="PEDESTRIAN_STRUCK">Two-Wheeler / Pedestrian Hit</option>
                <option value="ROAD_HAZARD">Road Hazard / Traffic Blockage</option>
              </select>
            </div>

            <div>
              <label htmlFor="wit-desc" className="cc-label">What Did You Observe? (No guesses)</label>
              <textarea
                id="wit-desc"
                required
                minLength={8}
                rows={3}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="e.g., Motorcycle skid near NH-44 junction; rider alert / unresponsive, bleeding visible..."
                className="cc-input"
              />
            </div>

            <div className="rounded-xl border border-ops-border bg-ops-elevated/40 p-3 space-y-2.5">
              <label className="flex items-start gap-2 text-xs cursor-pointer">
                <input
                  type="checkbox"
                  checked={gpsConsent}
                  onChange={(e) => setGpsConsent(e.target.checked)}
                  className="mt-0.5"
                />
                <span>I consent to share my browser GPS coordinates with emergency dispatchers for this report only.</span>
              </label>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={handleCaptureGps}
                  disabled={locating}
                  className="cc-btn-teal py-1.5 px-3 text-xs"
                >
                  <Compass className={`h-3.5 w-3.5 ${locating ? 'animate-spin' : ''}`} />
                  {locating ? 'Locating...' : 'Capture Browser GPS'}
                </button>
                <input
                  value={lat}
                  onChange={(e) => setLat(e.target.value)}
                  placeholder="Lat (optional)"
                  className="cc-input w-28 text-xs py-1"
                  aria-label="Latitude"
                />
                <input
                  value={lon}
                  onChange={(e) => setLon(e.target.value)}
                  placeholder="Lon (optional)"
                  className="cc-input w-28 text-xs py-1"
                  aria-label="Longitude"
                />
              </div>
              <input
                value={locDesc}
                onChange={(e) => setLocDesc(e.target.value)}
                placeholder="Landmark / intersection (e.g., Five Roads Junction, Salem)"
                className="cc-input text-xs py-1.5"
                aria-label="Landmark description"
              />
            </div>

            <div>
              <label htmlFor="wit-photo" className="cc-label flex items-center gap-1.5">
                <Camera className="h-3.5 w-3.5" /> Scene Photo (Optional · JPG/PNG/WEBP)
              </label>
              <input
                id="wit-photo"
                type="file"
                accept="image/*"
                capture="environment"
                onChange={(e) => setPhoto(e.target.files?.[0] || null)}
                className="cc-input text-xs py-1.5"
              />
            </div>

            <button
              type="submit"
              disabled={submitting || !description.trim()}
              className="cc-btn-primary w-full py-2.5 text-sm"
            >
              {submitting ? 'Submitting Report...' : 'Submit Witness Report'}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
