'use client';

import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { crashcareService } from '@/services/crashcareService';
import { getApiBaseUrl, getReviewerToken, setReviewerToken } from '@/services/apiClient';
import type {
  AnalyticsSummaryResponse,
  DataMode,
  HealthResponse,
  IncidentRead,
  IncidentWorkspaceTab,
  NavSection,
} from '@/types/crashcare';

export interface ToastItem {
  id: string;
  title: string;
  message?: string;
  tone: 'success' | 'error' | 'info' | 'warning';
}

interface CommandCentreContextValue {
  activeSection: NavSection;
  setActiveSection: (section: NavSection) => void;
  incidentTab: IncidentWorkspaceTab;
  setIncidentTab: (tab: IncidentWorkspaceTab) => void;
  openIncidentWorkspace: (incidentId: number, tab?: IncidentWorkspaceTab) => void;
  globalSearch: string;
  setGlobalSearch: (q: string) => void;
  presentationMode: boolean;
  setPresentationMode: (enabled: boolean) => void;
  selectedIncidentId: number | null;
  setSelectedIncidentId: (id: number | null) => void;
  health: HealthResponse | null;
  healthError: string | null;
  summary: AnalyticsSummaryResponse | null;
  incidents: IncidentRead[];
  apiBaseUrl: string;
  reviewerTokenPresent: boolean;
  updateReviewerToken: (token: string) => void;
  theme: 'dark' | 'light';
  toggleTheme: () => void;
  dataMode: DataMode;
  setDataMode: (mode: DataMode) => void;
  refreshGlobalState: () => Promise<void>;
  refreshNonce: number;
  toasts: ToastItem[];
  pushToast: (toast: Omit<ToastItem, 'id'>) => void;
  dismissToast: (id: string) => void;
}

const CommandCentreContext = createContext<CommandCentreContextValue | null>(null);

export function CommandCentreProvider({ children }: { children: React.ReactNode }) {
  const [activeSection, setActiveSection] = useState<NavSection>('overview');
  const [incidentTab, setIncidentTab] = useState<IncidentWorkspaceTab>('overview');
  const [globalSearch, setGlobalSearch] = useState<string>('');
  const [presentationMode, setPresentationMode] = useState<boolean>(false);
  const [selectedIncidentId, setSelectedIncidentId] = useState<number | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [summary, setSummary] = useState<AnalyticsSummaryResponse | null>(null);
  const [rawIncidents, setRawIncidents] = useState<IncidentRead[]>([]);
  const [apiBaseUrl, setApiBaseUrlState] = useState<string>(getApiBaseUrl());
  const [reviewerTokenPresent, setReviewerTokenPresent] = useState<boolean>(false);
  const [theme, setTheme] = useState<'dark' | 'light'>('dark');
  const [dataMode, setDataModeState] = useState<DataMode>('HYBRID');
  const [refreshNonce, setRefreshNonce] = useState<number>(0);

  useEffect(() => {
    try {
      const savedMode = localStorage.getItem('crashcare.data_mode');
      if (savedMode === 'SIMULATION' || savedMode === 'HYBRID' || savedMode === 'LIVE-CONTEXT') {
        setDataModeState(savedMode);
      }
    } catch {
      // Ignore storage errors
    }
  }, []);

  const setDataMode = useCallback((mode: DataMode) => {
    setDataModeState(mode);
    try {
      localStorage.setItem('crashcare.data_mode', mode);
    } catch {
      // Ignore storage errors
    }
  }, []);

  const incidents = React.useMemo(
    () => (dataMode === 'LIVE-CONTEXT' ? rawIncidents.filter((i) => !i.simulation_mode) : rawIncidents),
    [dataMode, rawIncidents]
  );

  useEffect(() => {
    setSelectedIncidentId((prev) => {
      if (prev && incidents.some((i) => i.id === prev)) return prev;
      return incidents.length > 0 ? incidents[0].id : null;
    });
  }, [incidents]);

  useEffect(() => {
    try {
      const saved = localStorage.getItem('crashcare.theme');
      const initial: 'dark' | 'light' = saved === 'light' ? 'light' : 'dark';
      setTheme(initial);
      document.documentElement.dataset.theme = initial;
      document.documentElement.classList.toggle('dark', initial === 'dark');
    } catch {
      document.documentElement.dataset.theme = 'dark';
      document.documentElement.classList.add('dark');
    }
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next: 'dark' | 'light' = prev === 'dark' ? 'light' : 'dark';
      try {
        localStorage.setItem('crashcare.theme', next);
      } catch {
        // Ignore storage errors in private browsing
      }
      document.documentElement.dataset.theme = next;
      document.documentElement.classList.toggle('dark', next === 'dark');
      return next;
    });
  }, []);
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const openIncidentWorkspace = useCallback(
    (incidentId: number, tab: IncidentWorkspaceTab = 'overview') => {
      setSelectedIncidentId(incidentId);
      setIncidentTab(tab);
      setPresentationMode(false);
      setActiveSection('incidents');
    },
    []
  );

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const pushToast = useCallback(
    (toast: Omit<ToastItem, 'id'>) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      setToasts((prev) => [...prev.slice(-3), { ...toast, id }]);
      setTimeout(() => {
        dismissToast(id);
      }, 5000);
    },
    [dismissToast]
  );

  const updateReviewerToken = useCallback((token: string) => {
    setReviewerToken(token);
    setReviewerTokenPresent(Boolean(token.trim()));
  }, []);

  const refreshGlobalState = useCallback(async () => {
    setApiBaseUrlState(getApiBaseUrl());
    setReviewerTokenPresent(Boolean(getReviewerToken()));
    try {
      const [h, s, incs] = await Promise.all([
        crashcareService.getHealth(),
        crashcareService.getAnalyticsSummary(),
        crashcareService.listIncidents(100, 0),
      ]);
      setHealth(h);
      setHealthError(null);
      setSummary(s);
      setRawIncidents(incs);
      setSelectedIncidentId((prev) => {
        if (prev && incs.some((i) => i.id === prev)) return prev;
        return incs.length > 0 ? incs[0].id : null;
      });
    } catch (err) {
      setHealth(null);
      setHealthError(err instanceof Error ? err.message : 'Backend connection failed');
    }
    setRefreshNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    void refreshGlobalState();
  }, [refreshGlobalState]);

  return (
    <CommandCentreContext.Provider
      value={{
        activeSection,
        setActiveSection,
        incidentTab,
        setIncidentTab,
        openIncidentWorkspace,
        globalSearch,
        setGlobalSearch,
        presentationMode,
        setPresentationMode,
        selectedIncidentId,
        setSelectedIncidentId,
        health,
        healthError,
        summary,
        incidents,
        apiBaseUrl,
        reviewerTokenPresent,
        updateReviewerToken,
        theme,
        toggleTheme,
        dataMode,
        setDataMode,
        refreshGlobalState,
        refreshNonce,
        toasts,
        pushToast,
        dismissToast,
      }}
    >
      {children}
    </CommandCentreContext.Provider>
  );
}

export function useCommandCentre(): CommandCentreContextValue {
  const ctx = useContext(CommandCentreContext);
  if (!ctx) {
    throw new Error('useCommandCentre must be used inside CommandCentreProvider');
  }
  return ctx;
}
