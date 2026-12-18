'use client';

import React, { useEffect, useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Activity,
  AlertTriangle,
  Ambulance,
  BarChart3,
  Bell,
  Building2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  Clock,
  FileClock,
  FlaskConical,
  HeartPulse,
  Layers,
  LayoutDashboard,
  Menu,
  MonitorPlay,
  Moon,
  RefreshCw,
  Scale,
  Search,
  Settings,
  ShieldCheck,
  Siren,
  Sun,
  UserCheck,
  X,
} from 'lucide-react';
import { AboutDataDrawer } from '@/components/ui/AboutDataDrawer';
import { useCommandCentre } from '@/context/CommandCentreContext';
import type { DataMode, NavSection } from '@/types/crashcare';

interface NavEntry {
  id: NavSection;
  label: string;
  parentLabel?: string;
  icon: React.ComponentType<{ className?: string }>;
}

const PRIMARY_TOP: NavEntry[] = [
  { id: 'overview', label: 'Command Centre', icon: LayoutDashboard },
  { id: 'incidents', label: 'Incidents', icon: AlertTriangle },
  { id: 'evidence', label: 'Evidence Intelligence', icon: Layers },
  { id: 'injury', label: 'Injury Intelligence', icon: HeartPulse },
];

const RESOURCE_GROUP: NavEntry[] = [
  { id: 'ambulances', label: 'Ambulances', parentLabel: 'Emergency Resources', icon: Ambulance },
  { id: 'hospitals', label: 'Hospitals', parentLabel: 'Emergency Resources', icon: Building2 },
];

const PRIMARY_BOTTOM: NavEntry[] = [
  { id: 'handover', label: 'Emergency Handover', icon: ClipboardCheck },
  { id: 'simulation', label: 'Simulation Lab', icon: FlaskConical },
  { id: 'analytics', label: 'Analytics', icon: BarChart3 },
  { id: 'audit', label: 'Audit & History', icon: FileClock },
  { id: 'responsible-ai', label: 'Responsible AI', icon: Scale },
  { id: 'settings', label: 'Settings', icon: Settings },
];

const ALL_NAV_ENTRIES: NavEntry[] = [...PRIMARY_TOP, ...RESOURCE_GROUP, ...PRIMARY_BOTTOM];

export function CommandShell({ children }: { children: React.ReactNode }) {
  const {
    activeSection,
    setActiveSection,
    openIncidentWorkspace,
    presentationMode,
    setPresentationMode,
    health,
    healthError,
    summary,
    incidents,
    reviewerTokenPresent,
    theme,
    toggleTheme,
    dataMode,
    setDataMode,
    refreshGlobalState,
    toasts,
    dismissToast,
  } = useCommandCentre();

  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [resourcesOpen, setResourcesOpen] = useState(true);
  const [notifOpen, setNotifOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchFocused, setSearchFocused] = useState(false);
  const [clockText, setClockText] = useState('');
  const [refreshing, setRefreshing] = useState(false);
  const [aboutDataOpen, setAboutDataOpen] = useState(false);

  useEffect(() => {
    if (activeSection === 'ambulances' || activeSection === 'hospitals') {
      setResourcesOpen(true);
    }
  }, [activeSection]);

  useEffect(() => {
    const updateClock = () => {
      setClockText(
        new Date().toLocaleString(undefined, {
          month: 'short',
          day: '2-digit',
          hour: '2-digit',
          minute: '2-digit',
        })
      );
    };
    updateClock();
    const timer = setInterval(updateClock, 15000);
    return () => clearInterval(timer);
  }, []);

  const handleRefresh = async () => {
    setRefreshing(true);
    await refreshGlobalState();
    setRefreshing(false);
  };

  const priorityIncidents = useMemo(
    () =>
      incidents.filter(
        (i) =>
          i.status === 'OPEN' ||
          i.status === 'UNVERIFIED' ||
          i.priority === 'HIGH' ||
          i.priority === 'CRITICAL'
      ),
    [incidents]
  );

  const searchMatches = useMemo(() => {
    const q = searchQuery.trim().replace(/^#/, '').toLowerCase();
    if (!q) return [];
    return incidents
      .filter(
        (i) =>
          String(i.id).includes(q) ||
          i.incident_type.toLowerCase().includes(q) ||
          i.status.toLowerCase().includes(q) ||
          i.priority.toLowerCase().includes(q) ||
          `${i.latitude.toFixed(4)},${i.longitude.toFixed(4)}`.includes(q)
      )
      .slice(0, 6);
  }, [incidents, searchQuery]);

  const isHealthy = health?.status === 'healthy' && health?.database === 'connected';
  const hasSimulationData = Boolean(summary?.simulation_mode || incidents.some((i) => i.simulation_mode));
  const currentNav = ALL_NAV_ENTRIES.find((n) => n.id === activeSection) || ALL_NAV_ENTRIES[0];

  const renderNavButton = (item: NavEntry, isCollapsed: boolean, nested = false) => {
    const Icon = item.icon;
    const active = activeSection === item.id;
    return (
      <button
        key={item.id}
        type="button"
        onClick={() => {
          setActiveSection(item.id);
          setMobileOpen(false);
        }}
        aria-current={active ? 'page' : undefined}
        title={isCollapsed ? item.label : undefined}
        className={`w-full flex items-center gap-2.5 rounded-xl py-2 text-[13px] font-semibold transition-all duration-150 ${
          nested && !isCollapsed ? 'pl-8 pr-3' : 'px-3'
        } ${
          active
            ? 'bg-ops-elevated text-deep-navy shadow-soft border border-[#168C83]/35'
            : 'text-charcoal/80 hover:bg-ops-elevated hover:text-deep-navy'
        } ${isCollapsed ? 'justify-center px-2' : ''}`}
      >
        <Icon className={`h-4 w-4 shrink-0 ${active ? 'text-[#168C83]' : 'text-charcoal/60'}`} />
        {!isCollapsed && <span className="truncate flex-1 text-left">{item.label}</span>}
        {!isCollapsed && item.id === 'incidents' && priorityIncidents.length > 0 && (
          <span
            aria-label={`${priorityIncidents.length} active incidents`}
            className="rounded-full bg-red-50 border border-red-200 text-red-700 px-1.5 py-0.5 text-[10px] font-bold tabular-nums"
          >
            {priorityIncidents.length}
          </span>
        )}
      </button>
    );
  };

  const renderSidebarContent = (isCollapsed: boolean) => (
    <div className="flex h-full flex-col bg-white border-r border-[#E2ECF2]">
      {/* Brand Identity */}
      <div
        className={`border-b border-[#E2ECF2] flex items-center justify-between ${
          isCollapsed ? 'px-3 py-4' : 'px-4 py-3.5'
        }`}
      >
        <button
          type="button"
          onClick={() => {
            setActiveSection('overview');
            setMobileOpen(false);
          }}
          className="flex items-center gap-2.5 min-w-0 text-left"
        >
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-deep-navy text-white shadow-soft">
            <Activity className="h-5 w-5 text-[#7DE2DA]" />
          </div>
          {!isCollapsed && (
            <div className="min-w-0">
              <p className="text-sm font-bold tracking-tight text-deep-navy truncate">CrashCare AI</p>
              <p className="text-[10px] font-semibold tracking-wide uppercase text-[#168C83] truncate">
                Response Intelligence
              </p>
            </div>
          )}
        </button>
        <button
          type="button"
          onClick={() => setCollapsed((c) => !c)}
          className="hidden lg:inline-flex rounded-lg p-1 text-charcoal/60 hover:bg-light-powder hover:text-deep-navy"
          title={isCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-label={isCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {isCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
        </button>
      </div>

      {/* Navigation */}
      <nav aria-label="Primary navigation" className="flex-1 overflow-y-auto px-2.5 py-3 space-y-1">
        {PRIMARY_TOP.map((item) => renderNavButton(item, isCollapsed))}

        {/* Emergency Resources Group */}
        <div className="pt-1">
          {!isCollapsed ? (
            <>
              <button
                type="button"
                onClick={() => setResourcesOpen((o) => !o)}
                aria-expanded={resourcesOpen}
                className="w-full flex items-center justify-between gap-2 rounded-xl px-3 py-2 text-[12px] font-bold uppercase tracking-wider text-charcoal/70 hover:bg-[#F1F7FA] hover:text-deep-navy transition-colors"
              >
                <span className="flex items-center gap-2 min-w-0">
                  <Siren className="h-3.5 w-3.5 text-charcoal/60 shrink-0" />
                  <span className="truncate">Emergency Resources</span>
                </span>
                <ChevronDown
                  className={`h-3.5 w-3.5 shrink-0 transition-transform duration-150 ${
                    resourcesOpen ? 'rotate-180' : ''
                  }`}
                />
              </button>
              {resourcesOpen && (
                <div className="mt-0.5 space-y-0.5">
                  {RESOURCE_GROUP.map((item) => renderNavButton(item, false, true))}
                </div>
              )}
            </>
          ) : (
            <div className="space-y-1 pt-1 border-t border-[#E2ECF2]">
              {RESOURCE_GROUP.map((item) => renderNavButton(item, true))}
            </div>
          )}
        </div>

        <div className="pt-1 space-y-1">
          {PRIMARY_BOTTOM.map((item) => renderNavButton(item, isCollapsed))}
        </div>
      </nav>

      {/* Sidebar Status Footer */}
      {!isCollapsed && (
        <div className="p-3 border-t border-[#E2ECF2] bg-[#FAFDFE] space-y-1.5">
          <div className="flex items-center justify-between text-[11px]">
            <span className="text-charcoal/70 font-medium">Records</span>
            <span className="font-semibold text-deep-navy tabular-nums">
              {summary?.total_incidents ?? 0} inc · {summary?.total_evidences ?? 0} ev
            </span>
          </div>
          <div className="flex items-center justify-between text-[11px]">
            <span className="text-charcoal/70 font-medium">Data Mode</span>
            <span className={`font-bold ${dataMode === 'LIVE-CONTEXT' ? 'text-[#168C83]' : dataMode === 'HYBRID' ? 'text-sky-400' : 'text-amber-700'}`}>
              {dataMode}
            </span>
          </div>
          <div className="flex items-center justify-between gap-2 pt-1.5 border-t border-ops-border/60 text-[10px]">
            <a
              href="/witness"
              className="font-semibold text-[#168C83] hover:underline"
            >
              Mobile Witness Form ↗
            </a>
            <button
              type="button"
              onClick={() => setAboutDataOpen(true)}
              className="font-semibold text-ops-muted hover:text-ops-text underline"
            >
              About Data
            </button>
          </div>
        </div>
      )}
    </div>
  );

  return (
    <div className="min-h-screen flex bg-[#F6F9FB] text-deep-navy">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-xl focus:bg-deep-navy focus:px-4 focus:py-2 focus:text-xs focus:font-bold focus:text-white"
      >
        Skip to main workspace
      </a>

      {/* Desktop Collapsible Sidebar (hidden in Presentation Mode) */}
      {!presentationMode && (
        <aside
          className={`hidden lg:block shrink-0 sticky top-0 h-screen transition-all duration-200 ${
            collapsed ? 'w-[72px]' : 'w-64'
          }`}
        >
          {renderSidebarContent(collapsed)}
        </aside>
      )}

      {/* Mobile Drawer */}
      <AnimatePresence>
        {mobileOpen && !presentationMode && (
          <div className="fixed inset-0 z-50 lg:hidden flex" role="dialog" aria-modal="true" aria-label="Mobile navigation">
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setMobileOpen(false)}
              className="fixed inset-0 bg-deep-navy/35"
            />
            <motion.div
              initial={{ x: -260 }}
              animate={{ x: 0 }}
              exit={{ x: -260 }}
              transition={{ type: 'spring', damping: 28, stiffness: 280 }}
              className="relative w-64 max-w-[82vw] h-full z-10"
            >
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                className="absolute top-3 right-3 rounded-lg p-1.5 text-charcoal hover:bg-light-powder"
                aria-label="Close navigation menu"
              >
                <X className="h-4 w-4" />
              </button>
              {renderSidebarContent(false)}
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Header */}
        <header className="sticky top-0 z-30 bg-white border-b border-[#E2ECF2] px-4 sm:px-5 h-16 flex items-center justify-between gap-2">
          <div className="flex items-center gap-3 min-w-0 shrink-0">
            {!presentationMode && (
              <button
                type="button"
                onClick={() => setMobileOpen(true)}
                className="lg:hidden rounded-xl border border-[#DCEAF1] p-2 text-deep-navy hover:bg-light-powder"
                aria-label="Open navigation menu"
              >
                <Menu className="h-5 w-5" />
              </button>
            )}
            <div className="min-w-0">
              {currentNav.parentLabel && !presentationMode && (
                <p className="text-[10px] font-bold uppercase tracking-wider text-charcoal/60 leading-none mb-0.5">
                  {currentNav.parentLabel}
                </p>
              )}
              <p className="text-sm sm:text-base font-bold text-deep-navy whitespace-nowrap truncate">
                {presentationMode ? 'CrashCare AI · Presentation Briefing' : currentNav.label}
              </p>
            </div>
          </div>

          {/* Global Incident Search */}
          <div className="relative hidden 2xl:block w-56 shrink">
            <Search
              aria-hidden="true"
              className="h-4 w-4 text-charcoal/50 absolute left-3 top-2.5 pointer-events-none"
            />
            <input
              type="search"
              aria-label="Global incident search"
              value={searchQuery}
              onFocus={() => setSearchFocused(true)}
              onBlur={() => setTimeout(() => setSearchFocused(false), 180)}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search incidents (#ID, type, priority)..."
              className="w-full rounded-xl border border-[#DCEAF1] bg-[#F6F9FB] pl-9 pr-3 py-1.5 text-xs text-deep-navy placeholder:text-charcoal/50 focus:bg-white focus:border-[#168C83] focus:outline-none"
            />
            {searchFocused && searchQuery.trim() && (
              <div className="absolute left-0 right-0 mt-1.5 rounded-xl border border-[#E2ECF2] bg-white shadow-card-hover py-1.5 z-50">
                {searchMatches.length === 0 ? (
                  <p className="px-3 py-2 text-xs text-charcoal/65">No matching incidents found.</p>
                ) : (
                  searchMatches.map((inc) => (
                    <button
                      key={inc.id}
                      type="button"
                      onMouseDown={() => {
                        openIncidentWorkspace(inc.id, 'overview');
                        setSearchQuery('');
                      }}
                      className="w-full px-3 py-2 text-left hover:bg-light-powder/70 flex items-center justify-between gap-2 text-xs"
                    >
                      <span className="font-semibold text-deep-navy truncate">
                        Incident #{inc.id} · {inc.incident_type}
                      </span>
                      <span className="text-[10px] font-bold text-charcoal/70 shrink-0">
                        {inc.priority}
                      </span>
                    </button>
                  ))
                )}
              </div>
            )}
          </div>

          {/* Utility Strip */}
          <div className="flex items-center gap-2 shrink-0">
            <div
              className={`hidden 2xl:inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold ${
                isHealthy
                  ? 'border-[#9CE0D9] bg-ops-teal-soft text-[#116962]'
                  : 'border-red-200 bg-red-50 text-red-700'
              }`}
              title={healthError || 'FastAPI & SQLite connection status'}
            >
              <span className={`h-1.5 w-1.5 rounded-full ${isHealthy ? 'bg-[#168C83]' : 'bg-red-600'}`} />
              {isHealthy ? 'System Online' : 'Offline'}
            </div>

            {/* Unmistakable Global Data Mode Switch: SIMULATION | HYBRID | LIVE-CONTEXT */}
            <div
              role="group"
              aria-label="Global data mode"
              className="hidden lg:inline-flex items-center rounded-xl border border-ops-border bg-ops-elevated p-0.5 text-[10px] font-bold"
            >
              {(['SIMULATION', 'HYBRID', 'LIVE-CONTEXT'] as DataMode[]).map((mode) => {
                const active = dataMode === mode;
                return (
                  <button
                    key={mode}
                    type="button"
                    onClick={() => setDataMode(mode)}
                    className={`rounded-lg px-2 py-1 transition-colors whitespace-nowrap ${
                      active
                        ? mode === 'LIVE-CONTEXT'
                          ? 'bg-[#168C83] text-white'
                          : mode === 'HYBRID'
                            ? 'bg-deep-navy text-white'
                            : 'bg-amber-600 text-white'
                        : 'text-ops-muted hover:text-ops-text'
                    }`}
                  >
                    {mode}
                  </button>
                );
              })}
            </div>

            <button
              type="button"
              onClick={() => setAboutDataOpen(true)}
              className="hidden lg:inline-flex items-center gap-1 rounded-xl border border-ops-border bg-ops-surface px-2.5 py-1.5 text-[11px] font-semibold text-ops-muted hover:text-ops-text whitespace-nowrap"
              title="About external data sources, ODbL attribution & update cadence"
            >
              About Data
            </button>

            <div className="hidden 2xl:inline-flex items-center gap-1.5 text-[11px] font-medium text-charcoal/75 px-1.5">
              <Clock className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{clockText || 'Live'}</span>
            </div>

            {/* Notification Centre */}
            <div className="relative">
              <button
                type="button"
                onClick={() => setNotifOpen((o) => !o)}
                aria-expanded={notifOpen}
                aria-label="Notification centre"
                className="relative rounded-xl border border-[#DCEAF1] bg-white p-2 text-deep-navy hover:bg-light-powder"
              >
                <Bell className="h-4 w-4" />
                {priorityIncidents.length > 0 && (
                  <span className="absolute -top-1 -right-1 h-4 min-w-[16px] rounded-full bg-red-600 px-1 text-[10px] font-bold text-white flex items-center justify-center tabular-nums">
                    {priorityIncidents.length}
                  </span>
                )}
              </button>
              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 rounded-2xl border border-[#E2ECF2] bg-white p-3.5 shadow-card-hover z-50">
                  <div className="flex items-center justify-between pb-2 border-b border-[#E2ECF2]">
                    <p className="text-xs font-bold text-deep-navy">Active Notifications</p>
                    <button
                      type="button"
                      onClick={() => setNotifOpen(false)}
                      className="text-[11px] font-semibold text-charcoal/65 hover:text-deep-navy"
                    >
                      Close
                    </button>
                  </div>
                  <div className="mt-2 space-y-1.5 max-h-60 overflow-y-auto">
                    {priorityIncidents.length === 0 ? (
                      <p className="text-xs text-charcoal/65 py-3 text-center">
                        No active high-priority alerts.
                      </p>
                    ) : (
                      priorityIncidents.slice(0, 6).map((inc) => (
                        <button
                          key={inc.id}
                          type="button"
                          onClick={() => {
                            openIncidentWorkspace(inc.id, 'overview');
                            setNotifOpen(false);
                          }}
                          className="w-full rounded-xl p-2 text-left hover:bg-light-powder/60 transition-colors"
                        >
                          <div className="flex items-center justify-between text-xs font-semibold text-deep-navy">
                            <span>
                              Incident #{inc.id} · {inc.priority}
                            </span>
                            <span className="text-[10px] text-charcoal/65">{inc.status}</span>
                          </div>
                          <p className="text-[11px] text-charcoal/70 truncate mt-0.5">
                            {inc.incident_type} · {inc.latitude.toFixed(4)}, {inc.longitude.toFixed(4)}
                          </p>
                        </button>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* Presentation / Story Mode Toggle */}
            <button
              type="button"
              onClick={() => setPresentationMode(!presentationMode)}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                presentationMode
                  ? 'border-deep-navy bg-deep-navy text-white'
                  : 'border-[#DCEAF1] bg-white text-deep-navy hover:bg-light-powder'
              }`}
              title="Toggle dedicated judge-ready Story / Presentation Mode"
            >
              <MonitorPlay className="h-3.5 w-3.5" />
              <span className="hidden md:inline">
                {presentationMode ? 'Ops View' : 'Story Mode'}
              </span>
            </button>

            {/* Dark / Light Theme Toggle */}
            <button
              type="button"
              onClick={toggleTheme}
              className="rounded-xl border border-[#DCEAF1] bg-white p-2 text-deep-navy hover:bg-light-powder"
              title={`Switch to ${theme === 'dark' ? 'Light Clinical' : 'Dark Ops-Room'} theme`}
              aria-label={`Switch to ${theme === 'dark' ? 'Light Clinical' : 'Dark Ops-Room'} theme`}
            >
              {theme === 'dark' ? <Sun className="h-4 w-4 text-amber-400" /> : <Moon className="h-4 w-4" />}
            </button>

            {/* User / Settings Access */}
            <button
              type="button"
              onClick={() => {
                setPresentationMode(false);
                setActiveSection('settings');
              }}
              className={`hidden sm:inline-flex items-center gap-1.5 rounded-xl border px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                reviewerTokenPresent
                  ? 'border-[#9CE0D9] bg-ops-teal-soft text-[#116962]'
                  : 'border-[#DCEAF1] bg-white text-charcoal hover:bg-light-powder'
              }`}
              title="System settings & reviewer access session"
            >
              {reviewerTokenPresent ? (
                <ShieldCheck className="h-3.5 w-3.5" />
              ) : (
                <UserCheck className="h-3.5 w-3.5" />
              )}
              <span className="hidden md:inline">
                {reviewerTokenPresent ? 'Reviewer Active' : 'Read-Only'}
              </span>
            </button>

            <button
              type="button"
              onClick={() => void handleRefresh()}
              className="rounded-xl border border-[#DCEAF1] bg-white p-2 text-deep-navy hover:bg-light-powder"
              title="Refresh data"
              aria-label="Refresh backend data"
            >
              <RefreshCw className={`h-4 w-4 ${refreshing ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </header>

        {/* Main Workspace */}
        <main id="main-content" className="flex-1 px-4 sm:px-6 lg:px-8 py-6 max-w-[1440px] w-full mx-auto">
          <AnimatePresence mode="wait">
            <motion.div
              key={`${presentationMode ? 'pres' : activeSection}`}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -4 }}
              transition={{ duration: 0.16 }}
            >
              {children}
            </motion.div>
          </AnimatePresence>
        </main>
      </div>

      <AboutDataDrawer open={aboutDataOpen} onClose={() => setAboutDataOpen(false)} />

      {/* Toasts */}
      <div
        aria-live="polite"
        className="fixed bottom-4 right-4 z-50 flex flex-col gap-2 max-w-sm w-full pointer-events-none px-4 sm:px-0"
      >
        <AnimatePresence>
          {toasts.map((t) => (
            <motion.div
              key={t.id}
              initial={{ opacity: 0, y: 12, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, scale: 0.95 }}
              className={`pointer-events-auto rounded-xl border bg-white p-3.5 shadow-card-hover flex items-start justify-between gap-3 ${
                t.tone === 'error'
                  ? 'border-red-300'
                  : t.tone === 'warning'
                    ? 'border-amber-300'
                    : t.tone === 'success'
                      ? 'border-[#9CE0D9]'
                      : 'border-powder-blue'
              }`}
            >
              <div>
                <p className="text-xs font-bold text-deep-navy">{t.title}</p>
                {t.message && <p className="text-[11px] text-charcoal/80 mt-0.5">{t.message}</p>}
              </div>
              <button
                type="button"
                onClick={() => dismissToast(t.id)}
                aria-label="Dismiss notification"
                className="text-charcoal/50 hover:text-deep-navy"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </div>
  );
}
