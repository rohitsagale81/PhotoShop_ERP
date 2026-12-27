import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Lock, RefreshCw, Save, Upload } from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader } from '../../components/Feedback.jsx';
import { useSubscription } from '../../hooks/useSubscription.js';
import {
  getStudioSettingsApi,
  updateStudioSettingsApi,
  uploadLogoMetadataApi,
  uploadUpiQrMetadataApi,
} from './api.js';

const ALLOWED_MIMES = new Set(['image/png', 'image/jpeg', 'image/webp']);
const MAX_LOGO_BYTES = 2 * 1024 * 1024;
const MAX_QR_BYTES = 1 * 1024 * 1024;

function validateClientImage(file, maxBytes) {
  if (!file) return 'Please select an image file.';
  const lowerName = (file.name || '').toLowerCase();
  const lowerMime = (file.type || '').toLowerCase();
  if (lowerMime.includes('svg') || lowerName.endsWith('.svg') || lowerName.endsWith('.svgz')) {
    return 'SVG / SVGZ images are strictly blocked for security reasons. Upload PNG, JPG, or WebP.';
  }
  if (!ALLOWED_MIMES.has(lowerMime)) {
    return 'Unsupported file type. Allowed formats: PNG, JPEG, WebP.';
  }
  if (file.size <= 0 || file.size > maxBytes) {
    return `File size exceeds maximum limit (${Math.round(maxBytes / (1024 * 1024))} MB).`;
  }
  return null;
}

function mapToForm(data) {
  return {
    studioLegalName: data.studioLegalName || '',
    studioDisplayName: data.studioDisplayName || '',
    phoneE164: data.phoneE164 || '',
    email: data.email || '',
    addressLine1: data.addressLine1 || '',
    addressLine2: data.addressLine2 || '',
    city: data.city || '',
    stateName: data.stateName || '',
    stateCode: data.stateCode || '',
    postalCode: data.postalCode || '',
    countryCode: data.countryCode || 'IN',
    gstEnabled: Boolean(data.gstEnabled),
    gstin: data.gstin || '',
    taxLabel: data.taxLabel || 'GST',
    taxInclusiveDefault: Boolean(data.taxInclusiveDefault),
    currency: data.currency || 'INR',
    timezone: data.timezone || 'Asia/Kolkata',
    fyStartMonth: String(data.fyStartMonth ?? 4),
    invoicePrefix: data.invoicePrefix || 'INV',
    creditNotePrefix: data.creditNotePrefix || 'CN',
    receiptPrefix: data.receiptPrefix || 'RCP',
    bookingPrefix: data.bookingPrefix || 'BKG',
    orderPrefix: data.orderPrefix || 'ORD',
    defaultPrintFormat: data.defaultPrintFormat || 'a4',
    invoiceTerms: data.invoiceTerms || '',
    invoiceFooterNote: data.invoiceFooterNote || '',
    thermalFooterNote: data.thermalFooterNote || '',
    bankName: data.bankName || '',
    bankAccountName: data.bankAccountName || '',
    bankAccountMasked: data.bankAccountMasked || '',
    bankIfsc: data.bankIfsc || '',
    upiId: data.upiId || '',
  };
}

export function SettingsPage() {
  const { isGraceReadOnly, hasFeature } = useSubscription();
  const [form, setForm] = useState(null);
  const [version, setVersion] = useState(1);
  const [branding, setBranding] = useState({ logo: null, upiQr: null });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const [logoUploading, setLogoUploading] = useState(false);
  const [qrUploading, setQrUploading] = useState(false);
  const [assetError, setAssetError] = useState(null);

  const loadSettings = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getStudioSettingsApi();
      setForm(mapToForm(data));
      setVersion(data.version || 1);
      setBranding({ logo: data.logo || null, upiQr: data.upiQr || null });
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSettings();
  }, [loadSettings]);

  const disabledReason = isGraceReadOnly
    ? 'Disabled during read-only grace period. Renew your plan to modify settings.'
    : undefined;

  function setField(key, value) {
    setForm((prev) => ({ ...prev, [key]: value }));
  }

  async function handleSave(e) {
    e.preventDefault();
    if (!form) return;
    setSaving(true);
    setError(null);
    setNotice(null);

    const payload = {
      expectedVersion: version,
      studioLegalName: form.studioLegalName.trim(),
      studioDisplayName: form.studioDisplayName.trim(),
      addressLine1: form.addressLine1.trim() || null,
      addressLine2: form.addressLine2.trim() || null,
      city: form.city.trim() || null,
      stateName: form.stateName.trim() || null,
      stateCode: form.stateCode.trim(),
      postalCode: form.postalCode.trim() || null,
      countryCode: form.countryCode.trim().toUpperCase() || 'IN',
      gstEnabled: Boolean(form.gstEnabled),
      gstin: form.gstin.trim().toUpperCase(),
      taxLabel: form.taxLabel.trim() || 'GST',
      taxInclusiveDefault: Boolean(form.taxInclusiveDefault),
      currency: form.currency.trim().toUpperCase() || 'INR',
      timezone: form.timezone.trim() || 'Asia/Kolkata',
      fyStartMonth: Number(form.fyStartMonth) || 4,
      invoicePrefix: form.invoicePrefix.trim().toUpperCase(),
      creditNotePrefix: form.creditNotePrefix.trim().toUpperCase(),
      receiptPrefix: form.receiptPrefix.trim().toUpperCase(),
      bookingPrefix: form.bookingPrefix.trim().toUpperCase(),
      orderPrefix: form.orderPrefix.trim().toUpperCase(),
      defaultPrintFormat: form.defaultPrintFormat,
      invoiceTerms: form.invoiceTerms.trim() || null,
      invoiceFooterNote: form.invoiceFooterNote.trim() || null,
      thermalFooterNote: form.thermalFooterNote.trim() || null,
      bankName: form.bankName.trim() || null,
      bankAccountName: form.bankAccountName.trim() || null,
      bankAccountMasked: form.bankAccountMasked.trim() || null,
      bankIfsc: form.bankIfsc.trim().toUpperCase(),
      upiId: form.upiId.trim(),
    };
    if (form.phoneE164.trim()) payload.phoneE164 = form.phoneE164.trim();
    if (form.email.trim()) payload.email = form.email.trim();

    try {
      const updated = await updateStudioSettingsApi(payload);
      setForm(mapToForm(updated));
      setVersion(updated.version);
      setNotice(`Studio settings saved (v${updated.version}).`);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleAssetFile(kind, e) {
    const file = e.target.files?.[0];
    e.target.value = '';
    setAssetError(null);
    setNotice(null);
    if (!file) return;

    const maxBytes = kind === 'logo' ? MAX_LOGO_BYTES : MAX_QR_BYTES;
    const validationErr = validateClientImage(file, maxBytes);
    if (validationErr) {
      setAssetError({ code: 'INVALID_FILE', message: validationErr });
      return;
    }

    const setter = kind === 'logo' ? setLogoUploading : setQrUploading;
    const uploader = kind === 'logo' ? uploadLogoMetadataApi : uploadUpiQrMetadataApi;
    setter(true);
    try {
      const res = await uploader({
        filename: file.name,
        mimeType: file.type.toLowerCase(),
        sizeBytes: file.size,
      });
      setBranding((prev) => ({
        ...prev,
        [kind === 'logo' ? 'logo' : 'upiQr']: {
          objectKey: res.objectKey,
          mimeType: res.mimeType,
          sizeBytes: res.sizeBytes,
        },
      }));
      setVersion(res.version);
      setNotice(
        `${kind === 'logo' ? 'Logo' : 'UPI QR'} metadata validated & registered (object key assigned by server).`
      );
    } catch (err) {
      setAssetError(err.apiError || parseApiError(err));
    } finally {
      setter(false);
    }
  }

  if (loading || !form) {
    return (
      <div className="py-16 text-center text-sm text-slate-500">
        Loading studio settings...
      </div>
    );
  }

  const brandingLocked = !hasFeature('custom_branding');

  return (
    <div className="space-y-6">
      <PageHeader
        title="Studio Settings"
        subtitle={`Profile, India GST/FY numbering, UPI/bank details, and safe branding metadata (Version v${version}).`}
        action={
          <button type="button" onClick={loadSettings} className="btn-secondary text-xs">
            <RefreshCw className="h-3.5 w-3.5" />
            Reload
          </button>
        }
      />

      {notice && (
        <div className="flex items-center justify-between rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-800">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4" />
            {notice}
          </span>
          <button type="button" onClick={() => setNotice(null)} className="underline">
            Dismiss
          </button>
        </div>
      )}

      <ApiErrorBanner error={error} onDismiss={() => setError(null)} />
      {error?.code === 'STALE_VERSION' && (
        <div className="flex items-center justify-between rounded-lg border border-amber-300 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
          <span>Another session updated settings. Reload the latest version before saving.</span>
          <button type="button" onClick={loadSettings} className="btn-secondary px-3 py-1 text-xs">
            Reload Latest
          </button>
        </div>
      )}

      <form onSubmit={handleSave} className="space-y-6">
        {/* Studio Profile */}
        <section className="card-surface p-5 space-y-4">
          <h2 className="text-sm font-bold text-slate-900">Studio Profile & Address</h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Legal Name</label>
              <input
                disabled={isGraceReadOnly}
                required
                value={form.studioLegalName}
                onChange={(e) => setField('studioLegalName', e.target.value)}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Display Name</label>
              <input
                disabled={isGraceReadOnly}
                required
                value={form.studioDisplayName}
                onChange={(e) => setField('studioDisplayName', e.target.value)}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Phone (E.164, e.g. +919876543210)
              </label>
              <input
                disabled={isGraceReadOnly}
                value={form.phoneE164}
                onChange={(e) => setField('phoneE164', e.target.value)}
                placeholder="+919876543210"
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Email</label>
              <input
                disabled={isGraceReadOnly}
                type="email"
                value={form.email}
                onChange={(e) => setField('email', e.target.value)}
                className="input-field text-xs"
              />
            </div>
            <div className="lg:col-span-2">
              <label className="mb-1 block text-xs font-medium text-slate-700">Address Line 1</label>
              <input
                disabled={isGraceReadOnly}
                value={form.addressLine1}
                onChange={(e) => setField('addressLine1', e.target.value)}
                className="input-field text-xs"
              />
            </div>
            <div className="lg:col-span-2">
              <label className="mb-1 block text-xs font-medium text-slate-700">Address Line 2</label>
              <input
                disabled={isGraceReadOnly}
                value={form.addressLine2}
                onChange={(e) => setField('addressLine2', e.target.value)}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">City</label>
              <input
                disabled={isGraceReadOnly}
                value={form.city}
                onChange={(e) => setField('city', e.target.value)}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">State Name</label>
              <input
                disabled={isGraceReadOnly}
                value={form.stateName}
                onChange={(e) => setField('stateName', e.target.value)}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                GST State Code (2 digits)
              </label>
              <input
                disabled={isGraceReadOnly}
                maxLength={2}
                value={form.stateCode}
                onChange={(e) => setField('stateCode', e.target.value)}
                placeholder="27"
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Postal Code</label>
              <input
                disabled={isGraceReadOnly}
                value={form.postalCode}
                onChange={(e) => setField('postalCode', e.target.value)}
                className="input-field text-xs"
              />
            </div>
          </div>
        </section>

        {/* GST & FY */}
        <section className="card-surface p-5 space-y-4">
          <h2 className="text-sm font-bold text-slate-900">GST, Currency & Fiscal Year</h2>
          <div className="flex flex-wrap gap-6 text-xs">
            <label className="flex items-center gap-2 font-medium text-slate-700">
              <input
                type="checkbox"
                disabled={isGraceReadOnly}
                checked={form.gstEnabled}
                onChange={(e) => setField('gstEnabled', e.target.checked)}
              />
              GST Enabled (CGST/SGST/IGST)
            </label>
            <label className="flex items-center gap-2 font-medium text-slate-700">
              <input
                type="checkbox"
                disabled={isGraceReadOnly}
                checked={form.taxInclusiveDefault}
                onChange={(e) => setField('taxInclusiveDefault', e.target.checked)}
              />
              Prices are Tax-Inclusive by Default
            </label>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">GSTIN</label>
              <input
                disabled={isGraceReadOnly}
                value={form.gstin}
                onChange={(e) => setField('gstin', e.target.value.toUpperCase())}
                placeholder="27ABCDE1234F1Z5"
                className="input-field font-mono text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Tax Label</label>
              <input
                disabled={isGraceReadOnly}
                value={form.taxLabel}
                onChange={(e) => setField('taxLabel', e.target.value)}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Timezone (IANA)</label>
              <input
                disabled={isGraceReadOnly}
                value={form.timezone}
                onChange={(e) => setField('timezone', e.target.value)}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                FY Start Month (4 = April)
              </label>
              <input
                disabled={isGraceReadOnly}
                type="number"
                min="1"
                max="12"
                value={form.fyStartMonth}
                onChange={(e) => setField('fyStartMonth', e.target.value)}
                className="input-field text-xs"
              />
            </div>
          </div>
        </section>

        {/* Prefixes & Print Defaults */}
        <section className="card-surface p-5 space-y-4">
          <h2 className="text-sm font-bold text-slate-900">Document Prefixes & Print Settings</h2>
          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {[
              ['invoicePrefix', 'Invoice'],
              ['creditNotePrefix', 'Credit Note'],
              ['receiptPrefix', 'Receipt'],
              ['bookingPrefix', 'Booking'],
              ['orderPrefix', 'Order'],
            ].map(([key, label]) => (
              <div key={key}>
                <label className="mb-1 block text-xs font-medium text-slate-700">{label}</label>
                <input
                  disabled={isGraceReadOnly}
                  value={form[key]}
                  onChange={(e) => setField(key, e.target.value.toUpperCase())}
                  className="input-field font-mono text-xs"
                />
              </div>
            ))}
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Default Print</label>
              <select
                disabled={isGraceReadOnly}
                value={form.defaultPrintFormat}
                onChange={(e) => setField('defaultPrintFormat', e.target.value)}
                className="input-field text-xs"
              >
                <option value="a4">A4</option>
                <option value="thermal80">80mm Thermal</option>
                <option value="thermal58">58mm Thermal</option>
              </select>
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Invoice Terms</label>
              <textarea
                disabled={isGraceReadOnly}
                rows={2}
                value={form.invoiceTerms}
                onChange={(e) => setField('invoiceTerms', e.target.value)}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Invoice Footer Note
              </label>
              <textarea
                disabled={isGraceReadOnly}
                rows={2}
                value={form.invoiceFooterNote}
                onChange={(e) => setField('invoiceFooterNote', e.target.value)}
                className="input-field text-xs"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Thermal Receipt Footer Note
              </label>
              <input
                disabled={isGraceReadOnly}
                value={form.thermalFooterNote}
                onChange={(e) => setField('thermalFooterNote', e.target.value)}
                className="input-field text-xs"
              />
            </div>
          </div>
        </section>

        {/* Bank & UPI */}
        <section className="card-surface p-5 space-y-4">
          <h2 className="text-sm font-bold text-slate-900">UPI & Bank Details (Shown on Studio Invoices)</h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">UPI ID</label>
              <input
                disabled={isGraceReadOnly}
                value={form.upiId}
                onChange={(e) => setField('upiId', e.target.value)}
                placeholder="studio@upi"
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Bank Name</label>
              <input
                disabled={isGraceReadOnly}
                value={form.bankName}
                onChange={(e) => setField('bankName', e.target.value)}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Account Name</label>
              <input
                disabled={isGraceReadOnly}
                value={form.bankAccountName}
                onChange={(e) => setField('bankAccountName', e.target.value)}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Masked Account No
              </label>
              <input
                disabled={isGraceReadOnly}
                value={form.bankAccountMasked}
                onChange={(e) => setField('bankAccountMasked', e.target.value)}
                placeholder="XXXX-XXXX-1234"
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">IFSC</label>
              <input
                disabled={isGraceReadOnly}
                value={form.bankIfsc}
                onChange={(e) => setField('bankIfsc', e.target.value.toUpperCase())}
                placeholder="HDFC0001234"
                className="input-field font-mono text-xs"
              />
            </div>
          </div>
        </section>

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={isGraceReadOnly || saving}
            title={disabledReason}
            className="btn-primary"
          >
            <Save className="h-4 w-4" />
            {saving ? 'Saving...' : 'Save Studio Settings'}
          </button>
        </div>
      </form>

      {/* Branding Assets Metadata */}
      <section className="card-surface space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-900">Branding Logo & UPI QR Metadata</h2>
            <p className="text-xs text-slate-500">
              Safe PNG/JPG/WebP validation only — SVG/SVGZ strictly blocked. Server assigns isolated random object keys.
            </p>
          </div>
          {brandingLocked && (
            <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-800">
              <Lock className="h-3 w-3" />
              Requires custom_branding plan
            </span>
          )}
        </div>

        <ApiErrorBanner error={assetError} onDismiss={() => setAssetError(null)} />

        <div className="grid gap-4 md:grid-cols-2">
          {[
            { kind: 'logo', label: 'Studio Logo', maxMb: 2, info: branding.logo, busy: logoUploading },
            { kind: 'upi_qr', label: 'UPI QR Image', maxMb: 1, info: branding.upiQr, busy: qrUploading },
          ].map((asset) => (
            <div key={asset.kind} className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-slate-800">{asset.label}</span>
                <span className="text-[11px] text-slate-500">Max {asset.maxMb} MB • PNG/JPG/WebP</span>
              </div>
              {asset.info ? (
                <div className="rounded-lg bg-white px-3 py-2 font-mono text-[11px] text-slate-600 break-all">
                  <div>Key: {asset.info.objectKey}</div>
                  <div>
                    {asset.info.mimeType} • {Math.round(asset.info.sizeBytes / 1024)} KB
                  </div>
                </div>
              ) : (
                <p className="text-xs text-slate-500">No asset registered yet.</p>
              )}
              <label
                className={`inline-flex cursor-pointer items-center gap-2 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 ${
                  isGraceReadOnly || asset.busy ? 'pointer-events-none opacity-50' : ''
                }`}
                title={disabledReason}
              >
                <Upload className="h-3.5 w-3.5" />
                {asset.busy ? 'Validating...' : `Select ${asset.label}`}
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  className="hidden"
                  disabled={isGraceReadOnly || asset.busy}
                  onChange={(e) => handleAssetFile(asset.kind, e)}
                />
              </label>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
