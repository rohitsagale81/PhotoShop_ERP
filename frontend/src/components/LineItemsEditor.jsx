import React from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { formatInr, paiseToRupeeInput, rupeesToPaise } from '../utils/format.js';

/**
 * Shared multi-item editor for Bookings (`booking_items`) and Orders (`order_items`).
 * Keeps price & discount inputs in INR rupees and emits exact integer-paise payloads on submit.
 */
export function createEmptyLine() {
  return {
    key: `${Date.now()}_${Math.random().toString(16).slice(2)}`,
    serviceId: '',
    itemName: '',
    quantity: '1',
    unitPriceRupees: '',
    discountRupees: '0',
    taxRatePercent: '0',
  };
}

export function mapServerItemToDraft(item) {
  return {
    key: item.id || `${Date.now()}_${Math.random().toString(16).slice(2)}`,
    serviceId: item.serviceId || '',
    itemName: item.itemNameSnapshot || '',
    quantity: String(item.quantity || '1'),
    unitPriceRupees: paiseToRupeeInput(item.unitPriceMinor),
    discountRupees: paiseToRupeeInput(item.discountMinor || 0),
    taxRatePercent: String((item.taxRateBps || 0) / 100),
  };
}

export function serializeDraftLines(lines) {
  return lines
    .filter((l) => l.serviceId || l.itemName.trim())
    .map((l) => {
      const pricePaise = rupeesToPaise(l.unitPriceRupees);
      const discPaise = rupeesToPaise(l.discountRupees || '0') ?? 0;
      const taxBps = Math.round(Number(l.taxRatePercent || 0) * 100);
      const item = {
        quantity: String(l.quantity || '1'),
        discountMinor: discPaise,
        taxRateBps: Number.isFinite(taxBps) ? Math.min(10000, Math.max(0, taxBps)) : 0,
      };
      if (l.serviceId) item.serviceId = l.serviceId;
      if (l.itemName.trim()) item.itemName = l.itemName.trim();
      if (pricePaise !== null) item.unitPriceMinor = pricePaise;
      return item;
    });
}

function previewLineTotalPaise(line) {
  const qty = Number(line.quantity || 0);
  const price = rupeesToPaise(line.unitPriceRupees) ?? 0;
  const disc = rupeesToPaise(line.discountRupees || '0') ?? 0;
  const taxPct = Number(line.taxRatePercent || 0);
  const sub = Math.round(qty * price);
  const net = Math.max(0, sub - disc);
  const tax = Math.round((net * taxPct) / 100);
  return net + tax;
}

export function LineItemsEditor({ lines, onChange, services = [], disabled = false }) {
  function updateLine(idx, patch) {
    onChange(lines.map((l, i) => (i === idx ? { ...l, ...patch } : l)));
  }

  function handleSelectService(idx, serviceId) {
    const svc = services.find((s) => s.id === serviceId);
    if (!svc) {
      updateLine(idx, { serviceId: '' });
      return;
    }
    updateLine(idx, {
      serviceId: svc.id,
      itemName: svc.name,
      unitPriceRupees: paiseToRupeeInput(svc.defaultPriceMinor),
      taxRatePercent: String((svc.taxRateBps || 0) / 100),
    });
  }

  function addLine() {
    onChange([...lines, createEmptyLine()]);
  }

  function removeLine(idx) {
    onChange(lines.filter((_, i) => i !== idx));
  }

  const grandPreview = lines.reduce((sum, l) => sum + previewLineTotalPaise(l), 0);

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <label className="text-xs font-semibold uppercase tracking-wide text-slate-600">
          Line Items
        </label>
        <button
          type="button"
          disabled={disabled}
          onClick={addLine}
          className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          <Plus className="h-3.5 w-3.5" />
          Add Item
        </button>
      </div>

      {lines.length === 0 ? (
        <p className="rounded-lg border border-dashed border-slate-300 bg-slate-50 px-3 py-4 text-center text-xs text-slate-500">
          No items added yet. Click “Add Item” to attach catalog services or custom lines.
        </p>
      ) : (
        <div className="space-y-2">
          {lines.map((line, idx) => (
            <div
              key={line.key}
              className="grid grid-cols-2 gap-2.5 rounded-lg border border-slate-200 bg-slate-50 p-3 sm:grid-cols-12"
            >
              <div className="col-span-2 sm:col-span-4">
                <label className="mb-1 block text-[11px] font-medium text-slate-500">
                  Service (optional)
                </label>
                <select
                  disabled={disabled}
                  value={line.serviceId}
                  onChange={(e) => handleSelectService(idx, e.target.value)}
                  className="input-field py-1.5 text-base sm:text-xs"
                >
                  <option value="">Custom item...</option>
                  {services.map((svc) => (
                    <option key={svc.id} value={svc.id}>
                      {svc.name} ({formatInr(svc.defaultPriceMinor)})
                    </option>
                  ))}
                </select>
              </div>
              <div className="col-span-2 sm:col-span-3">
                <label className="mb-1 block text-[11px] font-medium text-slate-500">
                  Item Name
                </label>
                <input
                  disabled={disabled}
                  value={line.itemName}
                  onChange={(e) => updateLine(idx, { itemName: e.target.value })}
                  placeholder="e.g. 20 Passport Photos"
                  className="input-field py-1.5 text-base sm:text-xs"
                />
              </div>
              <div className="col-span-1 sm:col-span-1">
                <label className="mb-1 block text-[11px] font-medium text-slate-500">Qty</label>
                <input
                  disabled={disabled}
                  type="number"
                  step="0.001"
                  min="0.001"
                  value={line.quantity}
                  onChange={(e) => updateLine(idx, { quantity: e.target.value })}
                  className="input-field py-1.5 text-base sm:text-xs"
                />
              </div>
              <div className="col-span-1 sm:col-span-2">
                <label className="mb-1 block text-[11px] font-medium text-slate-500">
                  Rate (₹)
                </label>
                <input
                  disabled={disabled}
                  type="number"
                  step="0.01"
                  min="0"
                  value={line.unitPriceRupees}
                  onChange={(e) => updateLine(idx, { unitPriceRupees: e.target.value })}
                  placeholder="0.00"
                  className="input-field py-1.5 text-base sm:text-xs"
                />
              </div>
              <div className="col-span-1 sm:col-span-1">
                <label className="mb-1 block text-[11px] font-medium text-slate-500">GST%</label>
                <input
                  disabled={disabled}
                  type="number"
                  step="0.01"
                  min="0"
                  max="100"
                  value={line.taxRatePercent}
                  onChange={(e) => updateLine(idx, { taxRatePercent: e.target.value })}
                  className="input-field py-1.5 text-base sm:text-xs"
                />
              </div>
              <div className="col-span-1 flex items-end justify-end sm:col-span-1">
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => removeLine(idx)}
                  className="flex h-11 w-11 items-center justify-center rounded-md text-rose-500 hover:bg-rose-50 disabled:opacity-50 sm:h-9 sm:w-9"
                  aria-label="Remove item"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
              <div className="col-span-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500 sm:col-span-12">
                <div className="flex items-center gap-2">
                  <span>Discount (₹):</span>
                  <input
                    disabled={disabled}
                    type="number"
                    step="0.01"
                    min="0"
                    value={line.discountRupees}
                    onChange={(e) => updateLine(idx, { discountRupees: e.target.value })}
                    className="min-h-[38px] w-24 rounded border border-slate-300 bg-white px-2 py-1 text-base sm:min-h-0 sm:py-0.5 sm:text-[11px]"
                  />
                </div>
                <span className="font-semibold tabular-nums text-slate-700">
                  Est. Line Total: {formatInr(previewLineTotalPaise(line))}
                </span>
              </div>
            </div>
          ))}
        </div>
      )}

      {lines.length > 0 && (
        <div className="flex justify-end text-sm font-bold text-slate-900">
          Estimated Total (server-verified on save): {formatInr(grandPreview)}
        </div>
      )}
    </div>
  );
}
