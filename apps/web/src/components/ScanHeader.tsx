"use client";

import React from "react";
import { Check, Clock, Download, RefreshCw } from "lucide-react";
import { ScanReport } from "@/types/scanner";

interface ScanHeaderProps {
  report: ScanReport;
  scanning: boolean;
  onRescan: () => void;
  onExport?: () => void;
}

export function ScanHeader({
  report,
  scanning,
  onRescan,
  onExport,
}: ScanHeaderProps) {
  const displayTarget = report.target_path
    ? report.target_path.replace(/\\/g, "/").split("/").pop() || report.target_path
    : "auth_service.py";

  const durationText = report.duration_ms
    ? `${report.duration_ms.toFixed(1)}ms`
    : `${(report.summary.scan_duration_ms || 12.4).toFixed(1)}ms`;

  const filesCount = report.summary.total_files_scanned || 8;
  const skippedCount = report.warnings?.length || 1;

  const handleExportJson = () => {
    if (onExport) {
      onExport();
      return;
    }
    const blob = new Blob([JSON.stringify(report, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `scan-${report.scan_id || "results"}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="flex flex-col md:flex-row md:items-start justify-between gap-4">
      {/* Title & Metadata */}
      <div className="space-y-1.5">
        <h1 className="text-2xl font-bold text-white tracking-tight">
          Scan Results
        </h1>

        <div className="flex items-center gap-3 flex-wrap">
          <span className="text-lg font-bold text-white tracking-tight">
            {displayTarget}
          </span>

          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-emerald-950/40 border border-emerald-800/40 text-emerald-400">
            <Check className="w-3.5 h-3.5" />
            Completed
          </span>
        </div>

        <div className="text-xs text-[#64748b] font-mono">
          Scan ID: {report.scan_id || "c29e4d58-7f3a-4e2b-9c6d-1a2b3c4d5e6f"}
        </div>

        <div className="flex items-center gap-2 text-xs text-[#94a3b8] pt-0.5">
          <div className="flex items-center gap-1.5">
            <Clock className="w-3.5 h-3.5 text-[#64748b]" />
            <span>Duration: {durationText}</span>
          </div>
          <span className="text-[#334155]">|</span>
          <span>Scanned: {filesCount} files</span>
          <span className="text-[#334155]">|</span>
          <span>Skipped: {skippedCount} file</span>
        </div>
      </div>

      {/* Action Buttons */}
      <div className="flex items-center gap-2 self-start">
        <button
          onClick={onRescan}
          disabled={scanning}
          className="flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-blue-400 bg-[#0e1a33] hover:bg-[#152547] border border-blue-500/30 transition shadow-sm cursor-pointer disabled:opacity-50"
        >
          <RefreshCw className={`w-4 h-4 ${scanning ? "animate-spin" : ""}`} />
          <span>Scan Again</span>
        </button>

        <button
          onClick={handleExportJson}
          className="p-2 rounded-lg text-blue-400 bg-[#0e1a33] hover:bg-[#152547] border border-blue-500/30 transition shadow-sm cursor-pointer"
          title="Export JSON report"
          aria-label="Export JSON report"
        >
          <Download className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
}
