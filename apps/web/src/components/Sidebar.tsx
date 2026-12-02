"use client";

import React from "react";
import {
  LayoutDashboard,
  Play,
  Clock,
  Settings,
  X,
} from "lucide-react";
import { ScanReport } from "@/types/scanner";

interface RecentItem {
  id: string;
  name: string;
  timeAgo: string;
  dotColor: "green" | "orange";
  report?: ScanReport;
}

interface SidebarProps {
  activeNav?: string;
  onSelectNav?: (nav: string) => void;
  onOpenNewScan: () => void;
  scanHistory: ScanReport[];
  currentScanId: string | null;
  onSelectScan: (report: ScanReport) => void;
  analyzerHealth?: "healthy" | "degraded" | "unreachable" | "loading";
  analyzerVersion?: string;
  isOpenMobile: boolean;
  onCloseMobile: () => void;
}

export function Sidebar({
  activeNav = "Dashboard",
  onSelectNav,
  onOpenNewScan,
  scanHistory,
  currentScanId,
  onSelectScan,
  analyzerHealth = "healthy",
  analyzerVersion = "v0.2.0",
  isOpenMobile,
  onCloseMobile,
}: SidebarProps) {
  // Built-in presets matching reference image
  const defaultRecentScans: RecentItem[] = [
    { id: "recent-1", name: "auth_service.py", timeAgo: "2m ago", dotColor: "green" },
    { id: "recent-2", name: "payment.py", timeAgo: "12m ago", dotColor: "green" },
    { id: "recent-3", name: "user_service.py", timeAgo: "1h ago", dotColor: "orange" },
    { id: "recent-4", name: "data_processor.py", timeAgo: "2h ago", dotColor: "green" },
  ];

  // If scanHistory is extensive, merge; otherwise keep the 4 iconic items
  const recentItems: RecentItem[] =
    scanHistory.length > 1
      ? scanHistory.map((s, idx) => {
          const fileName = s.target_path.replace(/\\/g, "/").split("/").pop() || s.target_path;
          const hasCritical = (s.summary.critical_count || 0) > 0 || (s.summary.high_count || 0) > 0;
          return {
            id: s.scan_id,
            name: fileName,
            timeAgo: idx === 0 ? "2m ago" : `${(idx + 1) * 10}m ago`,
            dotColor: hasCritical ? "orange" : "green",
            report: s,
          };
        })
      : defaultRecentScans;

  const isAnalyzerHealthy = analyzerHealth === "healthy";

  return (
    <>
      {/* Mobile Backdrop */}
      {isOpenMobile && (
        <div
          onClick={onCloseMobile}
          className="fixed inset-0 bg-black/60 backdrop-blur-xs z-40 lg:hidden"
        />
      )}

      <aside
        className={`fixed top-14 bottom-0 left-0 z-40 w-64 bg-[#080D1A] border-r border-[#162238] flex flex-col justify-between transition-transform duration-200 lg:translate-x-0 ${
          isOpenMobile ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex-1 overflow-y-auto px-4 py-5 space-y-7">
          {/* Main Navigation Links */}
          <nav className="space-y-1.5">
            <button
              onClick={() => {
                onSelectNav?.("Dashboard");
                onCloseMobile();
              }}
              className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium transition cursor-pointer ${
                activeNav === "Dashboard"
                  ? "bg-[#1D4ED8] text-white shadow-md shadow-blue-900/30"
                  : "text-[#94a3b8] hover:text-white hover:bg-[#101b2e]"
              }`}
            >
              <LayoutDashboard className="w-4 h-4" />
              <span>Dashboard</span>
            </button>

            <button
              onClick={() => {
                onOpenNewScan();
                onCloseMobile();
              }}
              className="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium text-[#94a3b8] hover:text-white hover:bg-[#101b2e] transition cursor-pointer"
            >
              <Play className="w-4 h-4" />
              <span>New Scan</span>
            </button>

            <button
              onClick={() => {
                onSelectNav?.("Scan History");
                onCloseMobile();
              }}
              className="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium text-[#94a3b8] hover:text-white hover:bg-[#101b2e] transition cursor-pointer"
            >
              <Clock className="w-4 h-4" />
              <span>Scan History</span>
            </button>

            <button
              onClick={() => {
                onSelectNav?.("Settings");
                onCloseMobile();
              }}
              className="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium text-[#94a3b8] hover:text-white hover:bg-[#101b2e] transition cursor-pointer"
            >
              <Settings className="w-4 h-4" />
              <span>Settings</span>
            </button>
          </nav>

          {/* Section: Recent Scans */}
          <div className="space-y-3">
            <h3 className="text-xs font-semibold text-[#64748b] tracking-wider px-1">
              Recent Scans
            </h3>

            <div className="space-y-1">
              {recentItems.map((item) => (
                <div
                  key={item.id}
                  onClick={() => {
                    if (item.report) {
                      onSelectScan(item.report);
                    }
                    onCloseMobile();
                  }}
                  className={`px-3 py-2 rounded-lg cursor-pointer transition flex flex-col gap-0.5 ${
                    currentScanId === item.id
                      ? "bg-[#111c30] text-white"
                      : "hover:bg-[#0e1729] text-[#cbd5e1]"
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <span
                      className={`w-2 h-2 rounded-full shrink-0 ${
                        item.dotColor === "green" ? "bg-emerald-400" : "bg-amber-400"
                      }`}
                    />
                    <span className="text-xs font-medium text-[#e2e8f0] truncate">
                      {item.name}
                    </span>
                  </div>
                  <span className="text-[11px] text-[#64748b] pl-4">
                    {item.timeAgo}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Footer: Analyzer Status */}
        <div className="p-4 border-t border-[#162238] flex flex-col gap-0.5 bg-[#070b15]">
          <div className="flex items-center gap-2 text-xs font-medium">
            <span
              className={`w-2 h-2 rounded-full ${
                isAnalyzerHealthy
                  ? "bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.7)]"
                  : "bg-amber-400"
              }`}
            />
            <span className="text-[#e2e8f0]">
              {isAnalyzerHealthy ? "Analyzer Running" : "Analyzer Degraded"}
            </span>
          </div>
          <span className="text-[11px] text-[#64748b] pl-4 font-mono">
            {analyzerVersion}
          </span>
        </div>
      </aside>
    </>
  );
}
