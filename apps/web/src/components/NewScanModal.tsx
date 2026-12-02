"use client";

import React, { useState } from "react";
import { X, Play, Loader2, FolderGit2, AlertCircle, FileCode } from "lucide-react";

interface NewScanModalProps {
  isOpen: boolean;
  onClose: () => void;
  onRunScan: (path: string) => Promise<void>;
  scanning: boolean;
  error: string | null;
}

export function NewScanModal({
  isOpen,
  onClose,
  onRunScan,
  scanning,
  error,
}: NewScanModalProps) {
  const [targetPath, setTargetPath] = useState("examples/buggy-python-project");

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (targetPath.trim() && !scanning) {
      await onRunScan(targetPath.trim());
      onClose();
    }
  };

  const presets = [
    {
      label: "Buggy Python Project",
      desc: "Sample repository with 4 intentional logging defects",
      path: "examples/buggy-python-project",
    },
    {
      label: "Clean Sample Code",
      desc: "Demonstrates 100% compliant logging (0 findings)",
      path: "examples/clean_sample.py",
    },
    {
      label: "Syntax Error Test",
      desc: "Graceful syntax error handling check",
      path: "examples/syntax_error_sample.py",
    },
    {
      label: "FastAPI Analyzer Engine",
      desc: "Analyzer microservice internal codebase",
      path: "services/analyzer/app",
    },
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs">
      <div className="w-full max-w-lg bg-[#0c1523] border border-[#1a2535] rounded-lg shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        {/* Header */}
        <div className="px-4 py-3 border-b border-[#1a2535] flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-6 h-6 rounded bg-[#131f30] border border-[#243347] flex items-center justify-center text-blue-400">
              <FolderGit2 className="w-3.5 h-3.5" />
            </div>
            <div>
              <h2 className="text-[13px] font-medium text-[#e2e8f0]">
                Run Static Codebase Scan
              </h2>
              <p className="text-[11px] text-[#64748b]">
                Deterministic Python AST analysis for logging anti-patterns
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            disabled={scanning}
            className="p-1 rounded text-[#475569] hover:text-[#94a3b8] hover:bg-[#131f30] transition"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* Form Body */}
        <form onSubmit={handleSubmit} className="p-4 space-y-3.5">
          <div className="space-y-1">
            <label className="text-[11px] text-[#94a3b8] flex items-center justify-between">
              <span>Target Directory or Python File</span>
              <span className="font-code text-[10px] text-[#475569]">workspace relative</span>
            </label>
            <input
              type="text"
              value={targetPath}
              onChange={(e) => setTargetPath(e.target.value)}
              placeholder="e.g. examples/buggy-python-project"
              disabled={scanning}
              className="w-full px-3 py-1.5 text-[12px] font-code rounded bg-[#0a1220] border border-[#1a2535] text-[#e2e8f0] placeholder-[#475569] focus:outline-none focus:border-blue-600/70 transition"
              autoFocus
            />
          </div>

          {/* Quick Presets */}
          <div className="space-y-1.5">
            <span className="text-[10px] font-code text-[#475569] uppercase tracking-wider block">
              Workspace Presets
            </span>
            <div className="grid grid-cols-1 gap-1">
              {presets.map((preset) => (
                <button
                  key={preset.path}
                  type="button"
                  onClick={() => setTargetPath(preset.path)}
                  className={`text-left p-2 rounded border transition flex items-start gap-2 ${
                    targetPath === preset.path
                      ? "bg-[#131f30] border-blue-600/60 text-[#e2e8f0]"
                      : "bg-[#0a1220] border-[#1a2535] text-[#94a3b8] hover:bg-[#101b2b] hover:text-[#e2e8f0]"
                  }`}
                >
                  <FileCode className="w-3.5 h-3.5 text-blue-400 shrink-0 mt-0.5" />
                  <div className="truncate flex-1">
                    <div className="flex items-center justify-between">
                      <span className="text-[12px] font-medium text-[#e2e8f0]">
                        {preset.label}
                      </span>
                      <span className="text-[10px] font-code text-blue-400/80">
                        {preset.path}
                      </span>
                    </div>
                    <span className="text-[10px] text-[#64748b] block truncate mt-0.5">
                      {preset.desc}
                    </span>
                  </div>
                </button>
              ))}
            </div>
          </div>

          {/* Error Alert */}
          {error && (
            <div className="p-2.5 rounded bg-rose-950/40 border border-rose-900/60 flex items-start gap-2 text-[11px] text-rose-300">
              <AlertCircle className="w-3.5 h-3.5 text-rose-400 shrink-0 mt-0.5" />
              <div>
                <span className="font-medium block text-rose-200">Scan Execution Error</span>
                <p className="text-[11px] text-rose-300/80">{error}</p>
              </div>
            </div>
          )}

          {/* Actions */}
          <div className="pt-2 flex items-center justify-end gap-2 border-t border-[#1a2535]">
            <button
              type="button"
              onClick={onClose}
              disabled={scanning}
              className="px-3 py-1 rounded text-[12px] text-[#94a3b8] hover:text-[#e2e8f0] hover:bg-[#131f30] transition"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={scanning || !targetPath.trim()}
              className="px-3 py-1 rounded text-[12px] font-medium bg-blue-600 hover:bg-blue-500 text-white flex items-center gap-1.5 transition disabled:opacity-50"
            >
              {scanning ? (
                <>
                  <Loader2 className="w-3 h-3 animate-spin" />
                  <span>Scanning AST…</span>
                </>
              ) : (
                <>
                  <Play className="w-3 h-3 fill-current" />
                  <span>Execute Scan</span>
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
