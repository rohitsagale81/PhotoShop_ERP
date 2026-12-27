/**
 * UI-only appearance hook for the Studio Owner workspace.
 *
 * Persists solely `{ mode, theme }` in localStorage under a non-sensitive UI key.
 * NEVER stores tokens, tenant IDs, emails, or any PII.
 */

import { useCallback, useEffect, useState } from 'react';

const STORAGE_KEY = 'photostudio_ui_appearance';

export const STUDIO_MODES = Object.freeze(['light', 'dark']);

export const STUDIO_THEMES = Object.freeze([
  {
    id: 'darkroom_amber',
    label: 'Darkroom Amber',
    swatch: '#B45309',
    darkSwatch: '#F59E0B',
    description: 'Warm shutter gold',
  },
  {
    id: 'gallery_slate',
    label: 'Gallery Slate',
    swatch: '#334155',
    darkSwatch: '#94A3B8',
    description: 'Architectural slate',
  },
  {
    id: 'botanical_sage',
    label: 'Botanical Sage',
    swatch: '#2F6F5E',
    darkSwatch: '#4FA38B',
    description: 'Calm darkroom sage',
  },
  {
    id: 'heritage_copper',
    label: 'Heritage Copper',
    swatch: '#9A3412',
    darkSwatch: '#EA580C',
    description: 'Heirloom terracotta',
  },
]);

const VALID_THEME_IDS = new Set(STUDIO_THEMES.map((t) => t.id));
const DEFAULT_APPEARANCE = { mode: 'light', theme: 'darkroom_amber' };

function readStoredAppearance() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_APPEARANCE;
    const parsed = JSON.parse(raw);
    const mode = STUDIO_MODES.includes(parsed?.mode) ? parsed.mode : DEFAULT_APPEARANCE.mode;
    const theme = VALID_THEME_IDS.has(parsed?.theme) ? parsed.theme : DEFAULT_APPEARANCE.theme;
    return { mode, theme };
  } catch {
    return DEFAULT_APPEARANCE;
  }
}

function writeStoredAppearance(next) {
  try {
    window.localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ mode: next.mode, theme: next.theme })
    );
  } catch {
    // Ignore storage quota / privacy-mode errors safely.
  }
}

export function useStudioAppearance() {
  const [appearance, setAppearance] = useState(readStoredAppearance);

  // Scope attributes strictly while StudioLayout is mounted so Landing / Admin keep their own palettes.
  useEffect(() => {
    const root = document.documentElement;
    root.setAttribute('data-studio-mode', appearance.mode);
    root.setAttribute('data-studio-theme', appearance.theme);
    return () => {
      root.removeAttribute('data-studio-mode');
      root.removeAttribute('data-studio-theme');
    };
  }, [appearance.mode, appearance.theme]);

  const setMode = useCallback((nextMode) => {
    if (!STUDIO_MODES.includes(nextMode)) return;
    setAppearance((prev) => {
      const updated = { ...prev, mode: nextMode };
      writeStoredAppearance(updated);
      return updated;
    });
  }, []);

  const toggleMode = useCallback(() => {
    setAppearance((prev) => {
      const updated = { ...prev, mode: prev.mode === 'dark' ? 'light' : 'dark' };
      writeStoredAppearance(updated);
      return updated;
    });
  }, []);

  const setTheme = useCallback((nextTheme) => {
    if (!VALID_THEME_IDS.has(nextTheme)) return;
    setAppearance((prev) => {
      const updated = { ...prev, theme: nextTheme };
      writeStoredAppearance(updated);
      return updated;
    });
  }, []);

  return {
    mode: appearance.mode,
    theme: appearance.theme,
    isDark: appearance.mode === 'dark',
    setMode,
    toggleMode,
    setTheme,
    themes: STUDIO_THEMES,
  };
}
