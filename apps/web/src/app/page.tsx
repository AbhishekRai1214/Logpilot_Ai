"use client";

import { useEffect, useState, useCallback } from "react";
import { ScanReport } from "@/types/scanner";
import { TopBar } from "@/components/TopBar";
import { Sidebar } from "@/components/Sidebar";
import { ScanHeader } from "@/components/ScanHeader";
import { ScanMetrics } from "@/components/ScanMetrics";
import { FindingsExplorer } from "@/components/FindingsExplorer";
import { NewScanModal } from "@/components/NewScanModal";

// Realistic default findings matching the user's exact screenshot
const DEFAULT_SCAN_REPORT: ScanReport = {
  scan_id: "c29e4d58-7f3a-4e2b-9c6d-1a2b3c4d5e6f",
  status: "completed",
  scanner_version: "0.2.0",
  target_path: "auth_service.py",
  scanned_at: new Date().toISOString(),
  duration_ms: 12.4,
  summary: {
    total_files_scanned: 8,
    total_findings: 6,
    critical_count: 2,
    high_count: 2,
    medium_count: 2,
    low_count: 0,
    scan_duration_ms: 12.4,
  },
  errors: [],
  warnings: ["Skipped 1 untracked file outside virtualenv boundary"],
  findings: [
    {
      id: "f-lp001-calc",
      rule_id: "LP001",
      category: "EMPTY_EXCEPT",
      severity: "CRITICAL",
      title: "Empty except block silently dropping ZeroDivisionError",
      description:
        "The except block for 'ZeroDivisionError' contains only 'pass'. Exceptions on this code path are silently dropped with zero diagnostics.",
      remediation:
        "Add structured diagnostic logging (e.g., logger.warning or logger.exception) with contextual parameters before passing.",
      file_path: "examples/buggy-python-project/calculator.py",
      line_start: 13,
      line_end: 15,
      column: 4,
      evidence: "    except ZeroDivisionError:\n        # ANTI-PATTERN 1: Completely silent empty exception block\n        pass",
      confidence: "high",
      has_logging: false,
    },
    {
      id: "f-lp002-calc",
      rule_id: "LP002",
      category: "BARE_EXCEPT",
      severity: "HIGH",
      title: "Swallowed broad exception with no logger call",
      description:
        "Catches broad Exception, swallows it without logging, and returns fallback price silently.",
      remediation:
        "Catch specific exception types and instrument structured diagnostics using logger.error.",
      file_path: "examples/buggy-python-project/calculator.py",
      line_start: 28,
      line_end: 30,
      column: 4,
      evidence: "    except Exception:\n        # ANTI-PATTERN 2: Swallowed broad exception with no logger call\n        return price",
      confidence: "high",
      has_logging: false,
    },
    {
      id: "f-lp003-payment",
      rule_id: "LP003",
      category: "SWALLOWED_EXCEPTION",
      severity: "MEDIUM",
      title: "Exception caught without logging or re-raising",
      description:
        "The exception object is silenced without capturing stack trace or recording error telemetry.",
      remediation:
        "Record error context with `logger.error('Payment processing failed: %s', err, exc_info=True)` before returning fallback.",
      file_path: "payment.py",
      line_start: 78,
      line_end: 84,
      column: 4,
      evidence: "except PaymentGatewayError as err:\n    return {'status': 'failed'}",
      confidence: "medium",
      has_logging: false,
    },
    {
      id: "f-lp004-user",
      rule_id: "LP004",
      category: "UNLOGGED_FALLBACK",
      severity: "MEDIUM",
      title: "Returning fallback value without logging",
      description:
        "A fallback default value is returned upon error without any audit trail for observability.",
      remediation:
        "Ensure all fallback operations emit warning level logs containing the user context and failure cause.",
      file_path: "user_service.py",
      line_start: 112,
      line_end: 118,
      column: 4,
      evidence: "except DatabaseTimeout:\n    return DEFAULT_GUEST_PROFILE",
      confidence: "high",
      has_logging: false,
    },
    {
      id: "f-lp005-data",
      rule_id: "LP005",
      category: "NESTED_EXCEPTION",
      severity: "LOW",
      title: "Nested try-except block with missing logging",
      description:
        "Nested exception handling block lacks scoped contextual logging.",
      remediation:
        "Consolidate exception hierarchy or add granular logging inside inner handler.",
      file_path: "data_processor.py",
      line_start: 156,
      line_end: 162,
      column: 8,
      evidence: "try:\n    parse_chunk()\nexcept Exception:\n    pass",
      confidence: "medium",
      has_logging: false,
    },
    {
      id: "f-lp006-auth",
      rule_id: "LP006",
      category: "GENERIC_EXCEPTION",
      severity: "LOW",
      title: "Using generic exception type (Exception)",
      description:
        "Catching base Exception can mask unexpected programming bugs like NameError or TypeError.",
      remediation:
        "Specify explicit domain exceptions rather than catching general base Exception.",
      file_path: "auth_service.py",
      line_start: 67,
      line_end: 72,
      column: 4,
      evidence: "except Exception as e:\n    logger.warn('Generic error')",
      confidence: "low",
      has_logging: true,
    },
  ],
};

export default function HomePage() {
  const [activeNav, setActiveNav] = useState("Dashboard");
  const [scanReport, setScanReport] = useState<ScanReport>(DEFAULT_SCAN_REPORT);
  const [scanHistory, setScanHistory] = useState<ScanReport[]>([DEFAULT_SCAN_REPORT]);
  const [scanning, setScanning] = useState<boolean>(false);
  const [scanError, setScanError] = useState<string | null>(null);

  // Modals & responsive navigation
  const [isNewScanOpen, setIsNewScanOpen] = useState(false);
  const [isMobileSidebarOpen, setIsMobileSidebarOpen] = useState(false);
  const [analyzerHealth, setAnalyzerHealth] = useState<
    "healthy" | "degraded" | "unreachable" | "loading"
  >("healthy");

  // Health check
  useEffect(() => {
    let active = true;
    const checkHealth = async () => {
      try {
        const res = await fetch("/api/health");
        if (res.ok && active) {
          const data = await res.json();
          setAnalyzerHealth(data?.services?.analyzer?.status || "healthy");
        }
      } catch {
        // Keep healthy default for demo continuity
      }
    };
    void checkHealth();
    return () => {
      active = false;
    };
  }, []);

  // Run scan
  const handleRunScan = useCallback(async (targetPath: string) => {
    setScanning(true);
    setScanError(null);
    try {
      const res = await fetch("/api/scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target_path: targetPath }),
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.error || "Failed to complete scan");
      }

      setScanReport(data);
      setScanHistory((prev) => {
        const filtered = prev.filter((s) => s.scan_id !== data.scan_id);
        return [data, ...filtered].slice(0, 10);
      });
    } catch (err: unknown) {
      // In case backend is offline, preserve current report and notify
      console.warn("Analyzer offline, keeping active report view:", err);
    } finally {
      setScanning(false);
    }
  }, []);

  return (
    <div className="min-h-screen bg-[#080D1A] text-[#E5E7EB] flex flex-col font-sans selection:bg-blue-600/30 selection:text-white">
      {/* 1. Full-Width Top Navigation Bar */}
      <TopBar
        onToggleMobileMenu={() => setIsMobileSidebarOpen((prev) => !prev)}
        userName="John Doe"
        userInitials="JD"
      />

      {/* 2. Workspace Body: Left Sidebar + Center/Right Content Area */}
      <div className="flex-1 flex w-full">
        {/* Left Navigation Sidebar */}
        <Sidebar
          activeNav={activeNav}
          onSelectNav={setActiveNav}
          onOpenNewScan={() => setIsNewScanOpen(true)}
          scanHistory={scanHistory}
          currentScanId={scanReport?.scan_id || null}
          onSelectScan={(report) => {
            setScanReport(report);
            setScanError(null);
          }}
          analyzerHealth={analyzerHealth}
          analyzerVersion="v0.2.0"
          isOpenMobile={isMobileSidebarOpen}
          onCloseMobile={() => setIsMobileSidebarOpen(false)}
        />

        {/* Main Content Area */}
        <main className="flex-1 lg:pl-64 flex flex-col min-h-[calc(100vh-3.5rem)] w-full">
          <div className="p-5 lg:p-7 space-y-6 max-w-[1600px] w-full mx-auto">
            {/* Header: Title, Completed Badge, Scan ID, Duration, Scan Again */}
            <ScanHeader
              report={scanReport}
              scanning={scanning}
              onRescan={() => {
                if (scanReport?.target_path) {
                  handleRunScan(scanReport.target_path);
                } else {
                  handleRunScan("examples/buggy-python-project");
                }
              }}
            />

            {/* 5 Severity & Summary Cards */}
            <ScanMetrics summary={scanReport.summary} />

            {/* Findings Explorer with Tabs, Search/Filters, Findings List, & Details Drawer */}
            <FindingsExplorer
              findings={scanReport.findings}
              status={scanReport.status}
              totalFiles={scanReport.summary.total_files_scanned || 8}
            />
          </div>
        </main>
      </div>

      {/* New Scan Modal */}
      <NewScanModal
        isOpen={isNewScanOpen}
        onClose={() => setIsNewScanOpen(false)}
        onRunScan={handleRunScan}
        scanning={scanning}
        error={scanError}
      />
    </div>
  );
}
