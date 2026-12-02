"use client";

import React from "react";
import { AlertCircle, AlertTriangle, Info } from "lucide-react";
import { ScanSummary } from "@/types/scanner";

interface ScanMetricsProps {
  summary: ScanSummary;
  selectedSeverity?: string;
  onSelectSeverity?: (severity: string) => void;
}

export function ScanMetrics({
  summary,
  selectedSeverity = "ALL",
  onSelectSeverity,
}: ScanMetricsProps) {
  const cards = [
    {
      id: "ALL",
      label: "Total Findings",
      count: summary.total_findings,
      icon: <AlertCircle className="w-4 h-4 text-rose-500" />,
    },
    {
      id: "CRITICAL",
      label: "Critical",
      count: summary.critical_count,
      icon: <AlertTriangle className="w-4 h-4 text-rose-500" />,
    },
    {
      id: "HIGH",
      label: "High",
      count: summary.high_count,
      icon: <AlertTriangle className="w-4 h-4 text-orange-500" />,
    },
    {
      id: "MEDIUM",
      label: "Medium",
      count: summary.medium_count,
      icon: <AlertCircle className="w-4 h-4 text-amber-400" />,
    },
    {
      id: "LOW",
      label: "Low",
      count: summary.low_count,
      icon: <Info className="w-4 h-4 text-blue-400" />,
    },
  ];

  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3.5">
      {cards.map((card) => {
        const isSelected = selectedSeverity === card.id;
        return (
          <div
            key={card.label}
            onClick={() => onSelectSeverity?.(card.id)}
            className={`p-4 rounded-xl bg-[#0D1526] border transition cursor-pointer select-none flex flex-col justify-between ${
              isSelected
                ? "border-blue-500 ring-1 ring-blue-500/30"
                : "border-[#1B273E] hover:border-[#2b3c5a]"
            }`}
          >
            <div className="flex items-center gap-2 text-xs font-medium text-[#94a3b8]">
              {card.icon}
              <span>{card.label}</span>
            </div>

            <div className="mt-3">
              <span className="text-2xl font-bold text-white tracking-tight">
                {card.count}
              </span>
            </div>
          </div>
        );
      })}
    </div>
  );
}
