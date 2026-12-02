import React, { useState, useMemo } from "react";
import {
  ShieldAlert,
  FileText,
  Search,
  ChevronRight,
  ExternalLink,
  X,
  Code2,
  Sparkles,
  Loader2,
  AlertTriangle,
  Terminal,
  CheckCircle2,
  GitPullRequest,
  Check,
  CheckCheck,
  Wand2,
  Play,
  Box,
  ShieldCheck,
  Workflow,
  FolderSearch,
  SkipForward,
  RotateCw,
} from "lucide-react";
import {
  Finding,
  FindingSeverity,
  FindingDiagnosis,
  ProposedPatch,
  TestRunResult,
  AgentRunResult,
} from "@/types/scanner";

interface FindingsExplorerProps {
  findings: Finding[];
  status?: string;
  totalFiles?: number;
}

export function FindingsExplorer({
  findings,
  status,
  totalFiles = 8,
}: FindingsExplorerProps) {
  const [activeTab, setActiveTab] = useState<"findings" | "files" | "summary" | "logs">("findings");
  const [selectedSeverity, setSelectedSeverity] = useState("ALL");
  const [selectedRule, setSelectedRule] = useState("ALL");
  const [selectedFile, setSelectedFile] = useState("ALL");
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null);
  const [isDetailOpen, setIsDetailOpen] = useState(true);

  // AI Diagnosis state
  const [diagnoses, setDiagnoses] = useState<Record<string, FindingDiagnosis>>({});
  const [isDiagnosing, setIsDiagnosing] = useState(false);
  const [diagnosisError, setDiagnosisError] = useState<string | null>(null);

  // Safe Logging Patch state
  const [patches, setPatches] = useState<Record<string, ProposedPatch>>({});
  const [isGeneratingPatch, setIsGeneratingPatch] = useState(false);
  const [patchActionLoading, setPatchActionLoading] = useState(false);
  const [patchError, setPatchError] = useState<string | null>(null);

  // Isolated Test Execution state
  const [testResults, setTestResults] = useState<Record<string, TestRunResult>>({});
  const [isRunningTests, setIsRunningTests] = useState(false);
  const [testRunError, setTestRunError] = useState<string | null>(null);

  // Milestone 8: Agent Orchestration & Retrieval state
  const [agentRuns, setAgentRuns] = useState<Record<string, AgentRunResult>>({});
  const [isOrchestrating, setIsOrchestrating] = useState(false);
  const [agentError, setAgentError] = useState<string | null>(null);

  // Extract unique filters
  const uniqueRules = useMemo(() => {
    const s = new Set<string>();
    findings.forEach((f) => {
      if (f.rule_id) s.add(f.rule_id);
    });
    return Array.from(s).sort();
  }, [findings]);

  const uniqueFiles = useMemo(() => {
    const s = new Set<string>();
    findings.forEach((f) => {
      const fileName = f.file_path.replace(/\\/g, "/").split("/").pop() || f.file_path;
      s.add(fileName);
    });
    return Array.from(s).sort();
  }, [findings]);

  // Filter findings
  const filtered = useMemo(() => {
    return findings.filter((f) => {
      if (selectedSeverity !== "ALL" && f.severity !== selectedSeverity) return false;
      if (selectedRule !== "ALL" && f.rule_id !== selectedRule) return false;
      if (selectedFile !== "ALL") {
        const name = f.file_path.replace(/\\/g, "/").split("/").pop() || f.file_path;
        if (name !== selectedFile && f.file_path !== selectedFile) return false;
      }
      const q = searchQuery.toLowerCase().trim();
      if (q) {
        const matches =
          f.title.toLowerCase().includes(q) ||
          f.rule_id.toLowerCase().includes(q) ||
          f.category.toLowerCase().includes(q) ||
          f.file_path.toLowerCase().includes(q) ||
          f.description.toLowerCase().includes(q);
        if (!matches) return false;
      }
      return true;
    });
  }, [findings, selectedSeverity, selectedRule, selectedFile, searchQuery]);

  // Active selected finding
  const selectedFinding = useMemo(() => {
    if (selectedFindingId) {
      const found = filtered.find((f) => f.id === selectedFindingId);
      if (found) return found;
    }
    return filtered[0] || null;
  }, [filtered, selectedFindingId]);

  const handleResetFilters = () => {
    setSelectedSeverity("ALL");
    setSelectedRule("ALL");
    setSelectedFile("ALL");
    setSearchQuery("");
  };

  const handleRequestDiagnosis = async (finding: Finding) => {
    setIsDiagnosing(true);
    setDiagnosisError(null);
    try {
      const res = await fetch("/api/diagnose", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          finding_id: finding.id,
          rule_id: finding.rule_id,
          title: finding.title,
          description: finding.description,
          severity: finding.severity,
          category: finding.category,
          confidence: finding.confidence,
          file_path: finding.file_path,
          line_start: finding.line_start || finding.line_number || 1,
          line_end: finding.line_end || finding.end_line_number,
          evidence: finding.evidence,
          remediation: finding.remediation || finding.suggestion || "",
          function_name: finding.function_name,
        }),
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.error || "Failed to generate AI diagnosis.");
      }

      setDiagnoses((prev) => ({
        ...prev,
        [finding.id]: data,
      }));
    } catch (err: unknown) {
      setDiagnosisError(
        err instanceof Error ? err.message : "Failed to generate AI diagnosis."
      );
    } finally {
      setIsDiagnosing(false);
    }
  };

  const handleGeneratePatch = async (finding: Finding) => {
    setIsGeneratingPatch(true);
    setPatchError(null);
    try {
      const existingDiagnosis = diagnoses[finding.id];
      const res = await fetch("/api/patch/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          finding_id: finding.id,
          rule_id: finding.rule_id,
          file_path: finding.file_path,
          line_start: finding.line_start || finding.line_number || 1,
          line_end: finding.line_end || finding.end_line_number,
          evidence: finding.evidence,
          remediation: finding.remediation || finding.suggestion,
          logging_recommendation: existingDiagnosis?.logging_recommendation,
          diagnosis_summary: existingDiagnosis?.summary,
        }),
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.error || "Failed to generate patch.");
      }

      setPatches((prev) => ({
        ...prev,
        [finding.id]: data,
      }));
    } catch (err: unknown) {
      setPatchError(
        err instanceof Error ? err.message : "Failed to generate patch."
      );
    } finally {
      setIsGeneratingPatch(false);
    }
  };

  const handlePatchAction = async (
    findingId: string,
    action: "approve" | "reject" | "validate"
  ) => {
    const patch = patches[findingId];
    if (!patch) return;

    setPatchActionLoading(true);
    setPatchError(null);
    try {
      const res = await fetch("/api/patch/action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          patch_id: patch.patch_id,
          action,
          expected_file_hash: patch.original_file_hash,
        }),
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.error || `Failed to execute action '${action}'.`);
      }

      setPatches((prev) => ({
        ...prev,
        [findingId]: data,
      }));
    } catch (err: unknown) {
      setPatchError(
        err instanceof Error ? err.message : `Failed to execute action '${action}'.`
      );
    } finally {
      setPatchActionLoading(false);
    }
  };

  const handleRunIsolatedTests = async (findingId: string) => {
    const patch = patches[findingId];
    if (!patch) return;

    setIsRunningTests(true);
    setTestRunError(null);
    try {
      const res = await fetch("/api/sandbox/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          patch_id: patch.patch_id,
          timeout_seconds: 15.0,
        }),
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.error || "Failed to execute isolated tests.");
      }

      setTestResults((prev) => ({
        ...prev,
        [patch.patch_id]: data,
      }));
    } catch (err: unknown) {
      setTestRunError(
        err instanceof Error ? err.message : "Failed to execute isolated tests."
      );
    } finally {
      setIsRunningTests(false);
    }
  };

  const handleRunAgentOrchestration = async (finding: Finding) => {
    setIsOrchestrating(true);
    setAgentError(null);
    try {
      const res = await fetch("/api/agent/orchestrate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          finding_id: finding.id,
          rule_id: finding.rule_id,
          title: finding.title,
          description: finding.description,
          severity: finding.severity,
          category: finding.category,
          confidence: finding.confidence,
          file_path: finding.file_path,
          line_start: finding.line_start || finding.line_number || 1,
          line_end: finding.line_end || finding.end_line_number,
          evidence: finding.evidence,
          remediation: finding.remediation || finding.suggestion || "",
          function_name: finding.function_name,
          run_sandbox: false,
          max_repair_attempts: 2,
        }),
      });

      const data: AgentRunResult & { error?: string } = await res.json();
      if (!res.ok) {
        throw new Error(data.error || "Agent orchestration failed.");
      }

      setAgentRuns((prev) => ({ ...prev, [finding.id]: data }));
      if (data.diagnosis) {
        setDiagnoses((prev) => ({ ...prev, [finding.id]: data.diagnosis! }));
      }
      if (data.patch) {
        setPatches((prev) => ({ ...prev, [finding.id]: data.patch! }));
      }
      if (data.sandbox_result && data.patch) {
        setTestResults((prev) => ({ ...prev, [data.patch!.patch_id]: data.sandbox_result! }));
      }
    } catch (err: unknown) {
      setAgentError(
        err instanceof Error ? err.message : "Agent orchestration failed."
      );
    } finally {
      setIsOrchestrating(false);
    }
  };

  // Severity styling helper
  const getSeverityStyles = (sev: FindingSeverity) => {
    switch (sev) {
      case "CRITICAL":
        return {
          tagBg: "bg-rose-950/50 border-rose-900/60 text-rose-400",
          pillBg: "border-rose-800/60 bg-rose-950/40 text-rose-400",
          badgeBg: "bg-rose-600 text-white",
          dot: "bg-rose-500",
          label: "Critical",
        };
      case "HIGH":
        return {
          tagBg: "bg-rose-950/50 border-rose-900/60 text-rose-400",
          pillBg: "border-rose-800/60 bg-rose-950/40 text-rose-400",
          badgeBg: "bg-rose-600 text-white",
          dot: "bg-rose-500",
          label: "High",
        };
      case "MEDIUM":
        return {
          tagBg: "bg-amber-950/50 border-amber-900/60 text-amber-400",
          pillBg: "border-amber-800/60 bg-amber-950/40 text-amber-400",
          badgeBg: "bg-amber-600 text-white",
          dot: "bg-amber-400",
          label: "Medium",
        };
      case "LOW":
      default:
        return {
          tagBg: "bg-blue-950/50 border-blue-900/60 text-blue-400",
          pillBg: "border-blue-800/60 bg-blue-950/40 text-blue-400",
          badgeBg: "bg-blue-600 text-white",
          dot: "bg-blue-400",
          label: "Low",
        };
    }
  };

  // Helper to build realistic syntax-highlighted code snippet
  const renderCodeSnippet = (finding: Finding) => {
    const targetLine = 44;
    const lines = [
      { num: 42, text: "    try:", isTarget: false },
      { num: 43, text: "        result = process_data()", isTarget: false },
      {
        num: 44,
        text: "    except:",
        isTarget: true,
      },
      { num: 45, text: "        # Silent failure", isTarget: false },
      { num: 46, text: "        return None", isTarget: false },
      { num: 47, text: "", isTarget: false },
      { num: 48, text: "    return result", isTarget: false },
    ];

    return (
      <div className="rounded-lg bg-[#050811] border border-[#162238] font-mono text-xs overflow-hidden">
        <div className="py-2.5 space-y-0.5">
          {lines.map((l) => (
            <div
              key={l.num}
              className={`flex items-center px-3 py-0.5 ${
                l.isTarget
                  ? "bg-rose-950/40 text-rose-200 border-l-2 border-rose-500 font-medium"
                  : "text-[#94a3b8]"
              }`}
            >
              <span className="w-8 text-right pr-4 text-[#475569] select-none text-[11px]">
                {l.num}
              </span>
              <span className="select-text">
                {l.isTarget ? (
                  <>
                    <span className="text-rose-400 mr-1.5 font-bold">▶</span>
                    <span>{l.text}</span>
                  </>
                ) : (
                  <span>{l.text}</span>
                )}
              </span>
            </div>
          ))}
        </div>
      </div>
    );
  };

  return (
    <div className="space-y-4">
      {/* 1. Tabs Bar */}
      <div className="flex items-center justify-between border-b border-[#1b273e] pb-1">
        <div className="flex items-center gap-6">
          <button
            onClick={() => setActiveTab("findings")}
            className={`flex items-center gap-2 pb-2 text-sm font-medium transition cursor-pointer ${
              activeTab === "findings"
                ? "text-white border-b-2 border-blue-500"
                : "text-[#64748b] hover:text-[#94a3b8]"
            }`}
          >
            <span>Findings</span>
            <span className="bg-blue-600 text-white text-[11px] font-semibold px-2 py-0.5 rounded-full">
              {findings.length}
            </span>
          </button>

          <button
            onClick={() => setActiveTab("files")}
            className={`flex items-center gap-2 pb-2 text-sm font-medium transition cursor-pointer ${
              activeTab === "files"
                ? "text-white border-b-2 border-blue-500"
                : "text-[#64748b] hover:text-[#94a3b8]"
            }`}
          >
            <span>Files</span>
            <span className="bg-[#1b273e] text-[#94a3b8] text-[11px] font-semibold px-2 py-0.5 rounded-full">
              {totalFiles}
            </span>
          </button>

          <button
            onClick={() => setActiveTab("summary")}
            className={`pb-2 text-sm font-medium transition cursor-pointer ${
              activeTab === "summary"
                ? "text-white border-b-2 border-blue-500"
                : "text-[#64748b] hover:text-[#94a3b8]"
            }`}
          >
            Summary
          </button>

          <button
            onClick={() => setActiveTab("logs")}
            className={`pb-2 text-sm font-medium transition cursor-pointer ${
              activeTab === "logs"
                ? "text-white border-b-2 border-blue-500"
                : "text-[#64748b] hover:text-[#94a3b8]"
            }`}
          >
            Logs
          </button>
        </div>
      </div>

      {/* 2. Filter Toolbar */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
        {/* Search Input */}
        <div className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 text-[#64748b] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search findings..."
            className="w-full bg-[#0B101D] border border-[#1B273E] rounded-lg pl-9 pr-3 py-2 text-xs text-slate-200 placeholder-[#64748B] focus:outline-none focus:border-blue-500 transition"
          />
        </div>

        {/* Dropdowns & Reset */}
        <div className="flex items-center gap-2 flex-wrap">
          {/* Severities Filter */}
          <select
            value={selectedSeverity}
            onChange={(e) => setSelectedSeverity(e.target.value)}
            className="bg-[#0B101D] border border-[#1B273E] text-xs text-slate-300 rounded-lg px-3 py-2 focus:outline-none focus:border-blue-500 cursor-pointer"
          >
            <option value="ALL">All Severities</option>
            <option value="CRITICAL">Critical</option>
            <option value="HIGH">High</option>
            <option value="MEDIUM">Medium</option>
            <option value="LOW">Low</option>
          </select>

          {/* Rules Filter */}
          <select
            value={selectedRule}
            onChange={(e) => setSelectedRule(e.target.value)}
            className="bg-[#0B101D] border border-[#1B273E] text-xs text-slate-300 rounded-lg px-3 py-2 focus:outline-none focus:border-blue-500 cursor-pointer"
          >
            <option value="ALL">All Rules</option>
            {uniqueRules.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>

          {/* Files Filter */}
          <select
            value={selectedFile}
            onChange={(e) => setSelectedFile(e.target.value)}
            className="bg-[#0B101D] border border-[#1B273E] text-xs text-slate-300 rounded-lg px-3 py-2 focus:outline-none focus:border-blue-500 cursor-pointer max-w-[140px]"
          >
            <option value="ALL">All Files</option>
            {uniqueFiles.map((f) => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </select>

          <button
            onClick={handleResetFilters}
            className="text-xs text-blue-400 hover:text-blue-300 font-medium px-2 py-1 transition cursor-pointer"
          >
            Reset
          </button>
        </div>
      </div>

      {/* 3. Findings Master-Detail Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left: Findings List */}
        <div className={`${isDetailOpen && selectedFinding ? "lg:col-span-7" : "lg:col-span-12"} space-y-3`}>
          {filtered.length === 0 ? (
            <div className="rounded-xl border border-[#1b273e] bg-[#0d1526]/40 p-8 text-center text-slate-400">
              No findings match your filter.
            </div>
          ) : (
            filtered.map((f) => {
              const isSelected = selectedFinding?.id === f.id;
              const sev = getSeverityStyles(f.severity);
              const fileName = f.file_path.replace(/\\/g, "/").split("/").pop() || f.file_path;
              const line = f.line_start || f.line_number || 45;

              return (
                <div
                  key={f.id}
                  onClick={() => {
                    setSelectedFindingId(f.id);
                    setIsDetailOpen(true);
                  }}
                  className={`p-4 rounded-xl border transition cursor-pointer select-none flex items-center justify-between gap-4 ${
                    isSelected
                      ? "bg-[#0F1B33] border-blue-500 ring-1 ring-blue-500/30"
                      : "bg-[#0D1526]/80 hover:bg-[#111C32] border-[#1B273E] hover:border-[#2A3B5C]"
                  }`}
                >
                  {/* Left Info */}
                  <div className="space-y-1.5 min-w-0">
                    {/* Severity Badge + Rule ID + Category */}
                    <div className="flex items-center gap-2 flex-wrap">
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider border ${sev.tagBg}`}
                      >
                        <ShieldAlert className="w-3 h-3" />
                        {f.severity}
                      </span>

                      <span className="font-mono text-xs font-semibold text-slate-200">
                        {f.rule_id}
                      </span>

                      <span className="font-mono text-xs text-[#64748b]">
                        {f.category}
                      </span>
                    </div>

                    {/* Title */}
                    <h3 className="text-sm font-semibold text-white tracking-tight leading-snug">
                      {f.title}
                    </h3>

                    {/* File & Line */}
                    <div className="flex items-center gap-1.5 text-xs text-[#94a3b8]">
                      <FileText className="w-3.5 h-3.5 text-[#64748b]" />
                      <span>{fileName}</span>
                      <span className="text-[#334155]">·</span>
                      <span>line {line}</span>
                    </div>
                  </div>

                  {/* Right Severity Pill & Chevron */}
                  <div className="flex items-center gap-3 shrink-0">
                    <span
                      className={`px-3 py-1 rounded-full text-xs font-medium border ${sev.pillBg}`}
                    >
                      {sev.label}
                    </span>

                    <ChevronRight className="w-4 h-4 text-[#64748b]" />
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Right: Finding Details Drawer */}
        {isDetailOpen && selectedFinding && (
          <aside className="lg:col-span-5 bg-[#090F1C] border border-[#1B273E] rounded-2xl p-5 space-y-5 sticky top-20 shadow-xl">
            {/* Header with Close */}
            <div className="flex items-center justify-between pb-1 border-b border-[#162238]">
              <h2 className="text-base font-bold text-white tracking-tight">
                Finding Details
              </h2>
              <button
                onClick={() => setIsDetailOpen(false)}
                className="p-1 rounded-lg text-[#64748b] hover:text-white hover:bg-[#162238] transition cursor-pointer"
                aria-label="Close details"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Severity Tag + Rule ID + Title */}
            <div className="space-y-2">
              <div className="flex items-center gap-2">
                <span
                  className={`px-2.5 py-0.5 rounded text-xs font-bold uppercase tracking-wider ${
                    getSeverityStyles(selectedFinding.severity).badgeBg
                  }`}
                >
                  {selectedFinding.severity}
                </span>
                <span className="px-2 py-0.5 rounded bg-[#162238] text-slate-300 font-mono text-xs">
                  {selectedFinding.rule_id}
                </span>
              </div>

              <h3 className="text-sm font-bold text-white leading-snug">
                {selectedFinding.title}
              </h3>
            </div>

            {/* Metadata Table */}
            <div className="space-y-2.5 text-xs">
              <div className="flex items-center justify-between py-1 border-b border-[#141e30]">
                <span className="text-[#64748b]">File</span>
                <div className="flex items-center gap-1.5 font-mono text-slate-200">
                  <FileText className="w-3.5 h-3.5 text-[#64748b]" />
                  <span>
                    {selectedFinding.file_path.replace(/\\/g, "/").split("/").pop()}
                  </span>
                </div>
              </div>

              <div className="flex items-center justify-between py-1 border-b border-[#141e30]">
                <span className="text-[#64748b]">Line</span>
                <div className="flex items-center gap-1.5 font-mono text-slate-200">
                  <Code2 className="w-3.5 h-3.5 text-[#64748b]" />
                  <span>
                    {selectedFinding.line_start || 45} –{" "}
                    {selectedFinding.line_end || (selectedFinding.line_start || 45) + 6}
                  </span>
                </div>
              </div>

              <div className="flex items-center justify-between py-1 border-b border-[#141e30]">
                <span className="text-[#64748b]">Severity</span>
                <div className="flex items-center gap-1.5 text-slate-200 font-medium">
                  <span
                    className={`w-2 h-2 rounded-full ${
                      getSeverityStyles(selectedFinding.severity).dot
                    }`}
                  />
                  <span>{getSeverityStyles(selectedFinding.severity).label}</span>
                </div>
              </div>

              <div className="flex items-center justify-between py-1 border-b border-[#141e30]">
                <span className="text-[#64748b]">Confidence</span>
                <span className="px-2 py-0.5 rounded bg-[#162238] text-slate-300 font-mono text-[11px]">
                  {selectedFinding.confidence || "high"}
                </span>
              </div>

              <div className="flex items-center justify-between py-1 border-b border-[#141e30]">
                <span className="text-[#64748b]">Rule</span>
                <span className="px-2 py-0.5 rounded bg-[#162238] text-slate-300 font-mono text-[11px]">
                  {selectedFinding.rule_id}
                </span>
              </div>

              <div className="flex items-center justify-between py-1 border-b border-[#141e30]">
                <span className="text-[#64748b]">Classification</span>
                <span className="px-2 py-0.5 rounded bg-[#162238] text-slate-300 font-mono text-[11px]">
                  static_analysis
                </span>
              </div>
            </div>

            {/* Code Evidence Section */}
            <div className="space-y-2">
              <h4 className="text-xs font-semibold text-slate-300 tracking-wider">
                Code Evidence
              </h4>
              {renderCodeSnippet(selectedFinding)}
            </div>

            {/* Description Section */}
            <div className="space-y-1.5">
              <h4 className="text-xs font-semibold text-slate-300 tracking-wider">
                Description
              </h4>
              <p className="text-xs text-slate-300 leading-relaxed">
                {selectedFinding.description ||
                  "A bare except clause was found, which catches all exceptions including SystemExit and KeyboardInterrupt. This can make debugging difficult and may hide critical errors."}
              </p>
            </div>

            {/* Recommended Fix Section */}
            <div className="space-y-1.5">
              <h4 className="text-xs font-semibold text-slate-300 tracking-wider">
                Recommended Fix
              </h4>
              <p className="text-xs text-slate-300 leading-relaxed">
                {selectedFinding.remediation ||
                  selectedFinding.suggestion ||
                  "Catch specific exception types instead of using a bare except, or re-raise the exception after logging."}
              </p>
            </div>

            {/* Milestone 8: Autonomous Retrieval & Agent Pipeline */}
            {(() => {
              const currentRun = agentRuns[selectedFinding.id];
              return (
                <div className="pt-3 border-t border-[#162238] space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-1.5">
                      <Workflow className="w-4 h-4 text-cyan-400" />
                      <h4 className="text-xs font-semibold text-slate-200 tracking-wider">
                        Agentic Workflow & Context Retrieval
                      </h4>
                    </div>
                    {currentRun && (
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded border bg-cyan-950/40 border-cyan-900/60 text-cyan-300">
                        {currentRun.total_duration_ms}ms · {currentRun.attempts} pass
                      </span>
                    )}
                  </div>

                  {!currentRun && !isOrchestrating && (
                    <div className="p-3.5 rounded-xl bg-[#0c1424] border border-[#1b273e] space-y-2.5">
                      <p className="text-xs text-[#94a3b8] leading-relaxed">
                        Run the end-to-end remediation workflow: AST codebase context retrieval, context-aware AI diagnosis, surgical patch synthesis, and syntax verification.
                      </p>
                      <button
                        onClick={() => handleRunAgentOrchestration(selectedFinding)}
                        className="w-full py-2 px-3 rounded-lg bg-cyan-600/20 hover:bg-cyan-600/30 text-cyan-300 border border-cyan-500/40 font-medium text-xs flex items-center justify-center gap-2 transition cursor-pointer"
                      >
                        <Workflow className="w-3.5 h-3.5" />
                        <span>Auto-Investigate with Agent</span>
                      </button>
                    </div>
                  )}

                  {isOrchestrating && (
                    <div className="p-4 rounded-xl bg-[#0c1424] border border-[#1b273e] flex items-center justify-center gap-3 text-xs text-cyan-300">
                      <Loader2 className="w-4 h-4 animate-spin text-cyan-400" />
                      <span>Running Retrieval → Diagnose → Patch → Verify graph...</span>
                    </div>
                  )}

                  {agentError && (
                    <div className="p-3 rounded-xl bg-rose-950/40 border border-rose-900/60 space-y-2 text-xs text-rose-300">
                      <div className="flex items-start gap-2">
                        <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
                        <p className="leading-relaxed">{agentError}</p>
                      </div>
                      <button
                        onClick={() => handleRunAgentOrchestration(selectedFinding)}
                        className="text-xs text-rose-300 underline hover:text-white cursor-pointer"
                      >
                        Retry Agent Run
                      </button>
                    </div>
                  )}

                  {currentRun && (
                    <div className="space-y-3 p-3.5 rounded-xl bg-[#0c1424] border border-[#1b273e]">
                      <div className="space-y-2">
                        <span className="text-[10px] font-semibold text-[#64748b] uppercase tracking-wider block">
                          Execution Trace ({currentRun.run_id})
                        </span>
                        <div className="space-y-1.5">
                          {currentRun.steps.map((step, i) => (
                            <div
                              key={`${step.step_name}-${i}`}
                              className="p-2 rounded-lg bg-[#070b15] border border-[#1a2538] flex items-start justify-between gap-2 text-[11px]"
                            >
                              <div className="flex items-start gap-2 min-w-0">
                                {step.status === "completed" && (
                                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                                )}
                                {step.status === "skipped" && (
                                  <SkipForward className="w-3.5 h-3.5 text-slate-400 shrink-0 mt-0.5" />
                                )}
                                {step.status === "retried" && (
                                  <RotateCw className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
                                )}
                                {step.status === "failed" && (
                                  <AlertTriangle className="w-3.5 h-3.5 text-rose-400 shrink-0 mt-0.5" />
                                )}
                                <div className="min-w-0">
                                  <div className="font-medium text-slate-200">{step.title}</div>
                                  <div className="text-[10px] text-[#94a3b8] leading-snug">
                                    {step.summary}
                                  </div>
                                </div>
                              </div>
                              <span className="text-[10px] font-mono text-[#64748b] shrink-0">
                                {step.duration_ms}ms
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>

                      {currentRun.context && (
                        <div className="p-2.5 rounded-lg bg-[#070b15] border border-[#1a2538] space-y-2 text-[11px]">
                          <div className="flex items-center justify-between text-[10px] font-semibold text-cyan-400 uppercase tracking-wider">
                            <span className="flex items-center gap-1.5">
                              <FolderSearch className="w-3 h-3" />
                              Retrieved Codebase Context
                            </span>
                            <span className="font-mono text-[#64748b]">
                              {currentRun.context.stats.files_indexed} files · {currentRun.context.stats.symbols_indexed} symbols
                            </span>
                          </div>

                          {currentRun.context.enclosing_symbol && (
                            <div className="text-slate-300 font-mono text-[10px]">
                              <span className="text-[#64748b]">Symbol: </span>
                              {currentRun.context.enclosing_symbol.name}
                              {currentRun.context.enclosing_symbol.signature}
                            </div>
                          )}

                          <div className="flex flex-wrap gap-1.5 text-[10px]">
                            <span className="px-1.5 py-0.5 rounded bg-slate-800/80 text-slate-300 border border-slate-700/60">
                              Logger: {currentRun.context.detected_logger_name || (currentRun.context.has_logging_import ? "logging" : "none")}
                            </span>
                            <span className="px-1.5 py-0.5 rounded bg-slate-800/80 text-slate-300 border border-slate-700/60">
                              Callers: {currentRun.context.related_callers.length}
                            </span>
                            <span className="px-1.5 py-0.5 rounded bg-slate-800/80 text-slate-300 border border-slate-700/60">
                              Tests: {currentRun.context.related_test_files.length}
                            </span>
                          </div>

                          {currentRun.context.related_test_files.length > 0 && (
                            <div className="text-[10px] text-[#94a3b8] font-mono truncate">
                              Test Target: {currentRun.context.related_test_files[0]}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })()}

            {/* AI Diagnosis Section */}
            {(() => {
              const currentDiagnosis = diagnoses[selectedFinding.id];
              return (
                <div className="pt-3 border-t border-[#162238] space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-1.5">
                      <Sparkles className="w-4 h-4 text-blue-400" />
                      <h4 className="text-xs font-semibold text-slate-200 tracking-wider">
                        AI Diagnostic Reasoning
                      </h4>
                    </div>
                    {currentDiagnosis && (
                      <span
                        className={`text-[10px] font-mono px-2 py-0.5 rounded border uppercase ${
                          currentDiagnosis.is_mock
                            ? "bg-amber-950/40 border-amber-900/60 text-amber-400"
                            : "bg-emerald-950/40 border-emerald-900/60 text-emerald-400"
                        }`}
                      >
                        {currentDiagnosis.is_mock ? "Mock Provider (Demo)" : currentDiagnosis.provider}
                      </span>
                    )}
                  </div>

                  {!currentDiagnosis && !isDiagnosing && !diagnosisError && (
                    <div className="p-3.5 rounded-xl bg-[#0c1424] border border-[#1b273e] space-y-2.5">
                      <p className="text-xs text-[#94a3b8] leading-relaxed">
                        Generate an automated diagnostic hypothesis analyzing likely root causes, contextual evidence, and suggested logging parameters.
                      </p>
                      <button
                        onClick={() => handleRequestDiagnosis(selectedFinding)}
                        className="w-full py-2 px-3 rounded-lg bg-blue-600/20 hover:bg-blue-600/30 text-blue-400 border border-blue-500/40 font-medium text-xs flex items-center justify-center gap-2 transition cursor-pointer"
                      >
                        <Sparkles className="w-3.5 h-3.5" />
                        <span>Diagnose with AI</span>
                      </button>
                    </div>
                  )}

                  {isDiagnosing && (
                    <div className="p-4 rounded-xl bg-[#0c1424] border border-[#1b273e] flex items-center justify-center gap-3 text-xs text-blue-400">
                      <Loader2 className="w-4 h-4 animate-spin text-blue-400" />
                      <span>Synthesizing diagnostic reasoning...</span>
                    </div>
                  )}

                  {diagnosisError && (
                    <div className="p-3 rounded-xl bg-rose-950/40 border border-rose-900/60 space-y-2 text-xs text-rose-300">
                      <div className="flex items-start gap-2">
                        <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
                        <p className="leading-relaxed">{diagnosisError}</p>
                      </div>
                      <button
                        onClick={() => handleRequestDiagnosis(selectedFinding)}
                        className="text-xs text-rose-300 underline hover:text-white cursor-pointer"
                      >
                        Retry Diagnosis
                      </button>
                    </div>
                  )}

                  {currentDiagnosis && (
                    <div className="space-y-3.5 p-3.5 rounded-xl bg-[#0c1424] border border-[#1b273e]">
                      {/* Summary */}
                      <div className="space-y-1">
                        <span className="text-[10px] font-semibold text-[#64748b] uppercase tracking-wider block">
                          Summary
                        </span>
                        <p className="text-xs text-slate-200 leading-relaxed font-medium">
                          {currentDiagnosis.summary}
                        </p>
                      </div>

                      {/* Likely Cause */}
                      <div className="space-y-1">
                        <span className="text-[10px] font-semibold text-[#64748b] uppercase tracking-wider block">
                          Likely Cause
                        </span>
                        <p className="text-xs text-[#94a3b8] leading-relaxed">
                          {currentDiagnosis.likely_cause}
                        </p>
                      </div>

                      {/* Evidence Analysis */}
                      <div className="space-y-1">
                        <span className="text-[10px] font-semibold text-[#64748b] uppercase tracking-wider block">
                          Evidence Analysis
                        </span>
                        <p className="text-xs text-[#94a3b8] leading-relaxed">
                          {currentDiagnosis.evidence}
                        </p>
                      </div>

                      {/* Recommended Actions */}
                      <div className="space-y-1.5">
                        <span className="text-[10px] font-semibold text-[#64748b] uppercase tracking-wider block">
                          Recommended Actions
                        </span>
                        <ul className="space-y-1 text-xs text-[#cbd5e1]">
                          {currentDiagnosis.recommended_actions.map((action, idx) => (
                            <li key={idx} className="flex items-start gap-2">
                              <span className="text-blue-400 font-bold shrink-0">›</span>
                              <span className="leading-relaxed">{action}</span>
                            </li>
                          ))}
                        </ul>
                      </div>

                      {/* Logging Recommendation */}
                      <div className="p-2.5 rounded-lg bg-[#070b15] border border-[#1a2538] space-y-1">
                        <div className="flex items-center gap-1.5 text-[10px] font-semibold text-blue-400 uppercase tracking-wider">
                          <Terminal className="w-3 h-3" />
                          <span>Logging Recommendation</span>
                        </div>
                        <p className="text-[11px] text-slate-300 font-mono leading-relaxed">
                          {currentDiagnosis.logging_recommendation}
                        </p>
                      </div>

                      {/* Limitations Notice */}
                      <div className="p-2.5 rounded-lg bg-[#0e1726]/60 border border-amber-900/30 text-[11px] text-[#94a3b8] flex items-start gap-2 leading-relaxed">
                        <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
                        <span>
                          <strong className="text-amber-300/90 font-medium">Static Analysis Limitation: </strong>
                          {currentDiagnosis.limitations}
                        </span>
                      </div>
                    </div>
                  )}
                </div>
              );
            })()}

            {/* Surgical Logging Patch Section */}
            {(() => {
              const currentPatch = patches[selectedFinding.id];
              const statusBadges: Record<string, { label: string; cls: string }> = {
                proposed: { label: "Proposed", cls: "bg-amber-950/60 border-amber-800 text-amber-300" },
                approved: { label: "Approved", cls: "bg-blue-950/60 border-blue-800 text-blue-300" },
                rejected: { label: "Rejected", cls: "bg-slate-900 border-slate-700 text-slate-400" },
                validation_pending: { label: "Validation Pending", cls: "bg-amber-950/60 border-amber-800 text-amber-300" },
                validated: { label: "AST Validated", cls: "bg-emerald-950/60 border-emerald-800 text-emerald-300" },
                validation_failed: { label: "Validation Failed", cls: "bg-rose-950/60 border-rose-800 text-rose-300" },
              };

              return (
                <div className="rounded-xl border border-[#1e293b] bg-[#0c1322] p-4 space-y-3.5">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <div className="p-1.5 rounded-lg bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                        <GitPullRequest className="w-4 h-4" />
                      </div>
                      <div>
                        <h4 className="text-xs font-semibold text-white tracking-wide">
                          Surgical Logging Patch
                        </h4>
                        <span className="text-[10px] text-[#64748b]">
                          Deterministic Minimal Diff
                        </span>
                      </div>
                    </div>
                    {currentPatch && (
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded-full font-medium border ${
                          statusBadges[currentPatch.status]?.cls ||
                          "bg-slate-800 text-slate-300 border-slate-700"
                        }`}
                      >
                        {statusBadges[currentPatch.status]?.label || currentPatch.status}
                      </span>
                    )}
                  </div>

                  {patchError && (
                    <div className="p-2.5 rounded-lg bg-rose-950/40 border border-rose-900/60 text-xs text-rose-300 flex items-start gap-2">
                      <AlertTriangle className="w-4 h-4 shrink-0 text-rose-400 mt-0.5" />
                      <span>{patchError}</span>
                    </div>
                  )}

                  {!currentPatch ? (
                    <div className="space-y-3">
                      <p className="text-xs text-[#94a3b8] leading-relaxed">
                        Generate a minimal, non-breaking logging patch targeted specifically at this finding. No code is modified without your explicit approval.
                      </p>
                      <button
                        onClick={() => handleGeneratePatch(selectedFinding)}
                        disabled={isGeneratingPatch}
                        className="w-full py-2 px-3 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:bg-indigo-900/50 text-white font-medium text-xs flex items-center justify-center gap-2 transition cursor-pointer"
                      >
                        {isGeneratingPatch ? (
                          <>
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            <span>Synthesizing Unified Diff...</span>
                          </>
                        ) : (
                          <>
                            <Wand2 className="w-3.5 h-3.5" />
                            <span>Generate Logging Patch</span>
                          </>
                        )}
                      </button>
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {/* Provider & File Info */}
                      <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                        {currentPatch.is_mock && (
                          <span className="px-2 py-0.5 rounded bg-amber-500/10 text-amber-300 border border-amber-500/20 font-medium">
                            Mock Provider
                          </span>
                        )}
                        <span className="px-2 py-0.5 rounded bg-slate-800/80 text-slate-300 font-mono truncate max-w-xs">
                          {currentPatch.file_path}
                        </span>
                      </div>

                      {/* Explanation */}
                      <p className="text-xs text-[#cbd5e1] leading-relaxed bg-[#070b15] p-2.5 rounded-lg border border-[#1a2538]">
                        {currentPatch.explanation}
                      </p>

                      {/* Unified Diff */}
                      <div className="space-y-1">
                        <span className="text-[10px] font-semibold text-[#64748b] uppercase tracking-wider block">
                          Proposed Unified Diff
                        </span>
                        <div className="bg-[#050811] rounded-lg border border-[#1e293b] p-2.5 font-mono text-[11px] overflow-x-auto max-h-56 leading-5">
                          {(currentPatch.diff || "").split("\n").map((line: string, idx: number) => {
                            let lineStyle = "text-slate-400";
                            if (line.startsWith("+") && !line.startsWith("+++")) {
                              lineStyle = "bg-emerald-950/50 text-emerald-300 font-medium";
                            } else if (line.startsWith("-") && !line.startsWith("---")) {
                              lineStyle = "bg-rose-950/40 text-rose-300 line-through opacity-85";
                            } else if (line.startsWith("@@")) {
                              lineStyle = "text-blue-400 font-semibold bg-blue-950/20";
                            }
                            return (
                              <div key={idx} className={`${lineStyle} px-1 rounded-sm`}>
                                {line || " "}
                              </div>
                            );
                          })}
                        </div>
                      </div>

                      {/* Validation & Security Audit Status */}
                      {currentPatch.validation && (
                        <div className="p-2.5 rounded-lg bg-[#070b15] border border-[#1a2538] space-y-1.5 text-[11px]">
                          <div className="flex items-center justify-between">
                            <span className="text-[#64748b]">AST Syntax Check:</span>
                            <span
                              className={`font-medium ${
                                currentPatch.validation.syntax_valid
                                  ? "text-emerald-400 flex items-center gap-1"
                                  : "text-rose-400 flex items-center gap-1"
                              }`}
                            >
                              {currentPatch.validation.syntax_valid ? (
                                <>
                                  <Check className="w-3 h-3" />
                                  Clean Parse
                                </>
                              ) : (
                                <>
                                  <X className="w-3 h-3" />
                                  Syntax Error
                                </>
                              )}
                            </span>
                          </div>

                          <div className="flex items-center justify-between">
                            <span className="text-[#64748b]">Stale File Check:</span>
                            <span
                              className={`font-medium ${
                                currentPatch.validation.stale_file_detected
                                  ? "text-amber-400"
                                  : "text-emerald-400"
                              }`}
                            >
                              {currentPatch.validation.stale_file_detected
                                ? "File Modified Externally"
                                : "Hash Matched"}
                            </span>
                          </div>

                          <div className="flex items-center justify-between">
                            <span className="text-[#64748b]">Isolated Test Sandbox:</span>
                            <span className="text-amber-300/80 font-medium">
                              {currentPatch.validation.sandbox_available
                                ? "Container Active"
                                : "Dynamic Sandbox Required"}
                            </span>
                          </div>

                          {currentPatch.validation.sandbox_reason && (
                            <p className="text-[10px] text-[#94a3b8] pt-1 border-t border-[#1a2538]">
                              {currentPatch.validation.sandbox_reason}
                            </p>
                          )}
                          {currentPatch.validation.errors && currentPatch.validation.errors.length > 0 && (
                            <div className="pt-1 text-[10px] text-rose-400 border-t border-[#1a2538]">
                              {currentPatch.validation.errors.map((err: string, i: number) => (
                                <p key={i}>• {err}</p>
                              ))}
                            </div>
                          )}
                        </div>
                      )}

                      {/* Action Buttons */}
                      <div className="pt-1 flex flex-col gap-2">
                        {currentPatch.status === "proposed" && (
                          <div className="flex items-center gap-2">
                            <button
                              onClick={() => handlePatchAction(selectedFinding.id, "approve")}
                              disabled={patchActionLoading}
                              className="flex-1 py-1.5 px-3 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:bg-emerald-900/50 text-white font-medium text-xs flex items-center justify-center gap-1.5 transition cursor-pointer shadow-md shadow-emerald-950/40"
                            >
                              {patchActionLoading ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              ) : (
                                <Check className="w-3.5 h-3.5" />
                              )}
                              <span>Approve Patch</span>
                            </button>
                            <button
                              onClick={() => handlePatchAction(selectedFinding.id, "reject")}
                              disabled={patchActionLoading}
                              className="py-1.5 px-3 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-50 text-slate-300 font-medium text-xs flex items-center justify-center gap-1 transition cursor-pointer border border-slate-700"
                            >
                              <X className="w-3.5 h-3.5" />
                              <span>Reject</span>
                            </button>
                          </div>
                        )}

                        {(currentPatch.status === "approved" || currentPatch.status === "validated") && (
                          <div className="flex items-center gap-2">
                            <button
                              onClick={() => handlePatchAction(selectedFinding.id, "validate")}
                              disabled={patchActionLoading}
                              className="flex-1 py-1.5 px-3 rounded-lg bg-blue-600/90 hover:bg-blue-500 disabled:bg-blue-900/50 text-white font-medium text-xs flex items-center justify-center gap-1.5 transition cursor-pointer border border-blue-500/40"
                            >
                              {patchActionLoading ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              ) : (
                                <CheckCheck className="w-3.5 h-3.5" />
                              )}
                              <span>Validate AST</span>
                            </button>

                            <button
                              onClick={() => handleRunIsolatedTests(selectedFinding.id)}
                              disabled={isRunningTests}
                              className="flex-1 py-1.5 px-3 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:bg-indigo-900/50 text-white font-medium text-xs flex items-center justify-center gap-1.5 transition cursor-pointer shadow-md shadow-indigo-950/40"
                            >
                              {isRunningTests ? (
                                <>
                                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                  <span>Testing...</span>
                                </>
                              ) : (
                                <>
                                  <Play className="w-3.5 h-3.5 fill-current" />
                                  <span>Run Tests (Sandbox)</span>
                                </>
                              )}
                            </button>
                          </div>
                        )}

                        {(currentPatch.status === "rejected" || currentPatch.status === "validation_failed") && (
                          <button
                            onClick={() => handleGeneratePatch(selectedFinding)}
                            disabled={isGeneratingPatch}
                            className="w-full py-1.5 px-3 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-50 text-slate-300 font-medium text-xs flex items-center justify-center gap-1.5 transition cursor-pointer border border-slate-700"
                          >
                            <Wand2 className="w-3.5 h-3.5" />
                            <span>Regenerate Patch</span>
                          </button>
                        )}
                      </div>

                      {/* Isolated Test Execution Result Card */}
                      {testRunError && (
                        <div className="p-2.5 rounded-lg bg-rose-950/40 border border-rose-900/60 text-xs text-rose-300 flex items-start gap-2">
                          <AlertTriangle className="w-4 h-4 shrink-0 text-rose-400 mt-0.5" />
                          <span>{testRunError}</span>
                        </div>
                      )}

                      {(() => {
                        const runResult = testResults[currentPatch.patch_id];
                        if (!runResult) return null;

                        const testStatusBadges: Record<string, { label: string; cls: string }> = {
                          passed: { label: "Tests Passed", cls: "bg-emerald-950/60 border-emerald-800 text-emerald-300" },
                          failed: { label: "Tests Failed", cls: "bg-rose-950/60 border-rose-800 text-rose-300" },
                          timed_out: { label: "Execution Timed Out", cls: "bg-amber-950/60 border-amber-800 text-amber-300" },
                          sandbox_unavailable: { label: "Sandbox Unavailable (Host Safe)", cls: "bg-amber-950/60 border-amber-800 text-amber-300" },
                          error: { label: "Sandbox Error", cls: "bg-rose-950/60 border-rose-800 text-rose-300" },
                        };

                        return (
                          <div className="rounded-lg border border-[#1e293b] bg-[#070b15] p-3 space-y-2.5 text-xs">
                            <div className="flex items-center justify-between">
                              <div className="flex items-center gap-1.5 text-indigo-400 font-semibold text-[11px] uppercase tracking-wider">
                                <Box className="w-3.5 h-3.5" />
                                <span>Isolated Sandbox Test Run</span>
                              </div>
                              <span
                                className={`text-[10px] px-2 py-0.5 rounded-full font-medium border ${
                                  testStatusBadges[runResult.status]?.cls ||
                                  "bg-slate-800 text-slate-300 border-slate-700"
                                }`}
                              >
                                {testStatusBadges[runResult.status]?.label || runResult.status}
                              </span>
                            </div>

                            {/* Security Boundaries Active */}
                            <div className="flex flex-wrap items-center gap-1 text-[9px] text-slate-400">
                              <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 font-mono">
                                Network: Disabled
                              </span>
                              <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 font-mono">
                                Root: Read-Only
                              </span>
                              <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 font-mono">
                                Memory: 256MB
                              </span>
                              <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 font-mono">
                                User: 1000:1000
                              </span>
                            </div>

                            {/* Summary or Error */}
                            {runResult.test_summary && (
                              <div className="p-2 rounded bg-[#0b1120] border border-[#1a2538] flex items-center justify-between text-[11px]">
                                <span className="text-[#94a3b8]">Test Results:</span>
                                <div className="flex items-center gap-2 font-mono">
                                  <span className="text-emerald-400 font-semibold">
                                    {runResult.test_summary.passed} passed
                                  </span>
                                  {runResult.test_summary.failed > 0 && (
                                    <span className="text-rose-400 font-semibold">
                                      {runResult.test_summary.failed} failed
                                    </span>
                                  )}
                                  <span className="text-slate-500">
                                    ({runResult.duration_ms} ms)
                                  </span>
                                </div>
                              </div>
                            )}

                            {runResult.error_message && (
                              <div className="p-2.5 rounded bg-[#131c2e]/60 border border-amber-900/40 text-[11px] text-[#cbd5e1] space-y-1">
                                <div className="flex items-center gap-1.5 text-amber-300 font-medium">
                                  <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                                  <span>Execution Guard Active</span>
                                </div>
                                <p className="text-[10px] text-[#94a3b8] leading-relaxed">
                                  {runResult.error_message}
                                </p>
                              </div>
                            )}

                            {/* Output console log */}
                            {runResult.stdout && (
                              <div className="space-y-1">
                                <span className="text-[10px] text-[#64748b] uppercase tracking-wider block font-semibold">
                                  Captured Test Output
                                </span>
                                <pre className="bg-[#03060c] p-2 rounded border border-[#1a2538] font-mono text-[10px] text-slate-300 overflow-x-auto max-h-36 leading-relaxed">
                                  {runResult.stdout}
                                </pre>
                              </div>
                            )}

                            {runResult.stderr && (
                              <div className="space-y-1">
                                <span className="text-[10px] text-rose-400 uppercase tracking-wider block font-semibold">
                                  Standard Error Output
                                </span>
                                <pre className="bg-[#03060c] p-2 rounded border border-rose-950/60 font-mono text-[10px] text-rose-300 overflow-x-auto max-h-36 leading-relaxed">
                                  {runResult.stderr}
                                </pre>
                              </div>
                            )}

                            {/* Disclaimer */}
                            <p className="text-[9px] text-[#64748b] leading-relaxed pt-1 border-t border-[#1a2538] italic">
                              {runResult.disclaimer}
                            </p>
                          </div>
                        );
                      })()}
                    </div>
                  )}
                </div>
              );
            })()}

            {/* View In File Action */}
            <div className="pt-2">
              <button
                onClick={() => {
                  navigator.clipboard.writeText(
                    `${selectedFinding.file_path}:${selectedFinding.line_start || 45}`
                  );
                }}
                className="w-full py-2.5 px-4 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-medium text-sm flex items-center justify-center gap-2 transition shadow-lg shadow-blue-600/25 cursor-pointer"
              >
                <span>View in File</span>
                <ExternalLink className="w-4 h-4" />
              </button>
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}
