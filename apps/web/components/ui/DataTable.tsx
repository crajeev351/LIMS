"use client";

import { useState, type ReactNode } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { cn } from "@/lib/utils";
import { EmptyState } from "./EmptyState";
import { SkeletonTableRow } from "./LoadingState";

export interface Column<T> {
  key: string;
  header: string;
  render?: (row: T) => ReactNode;
  sortable?: boolean;
  className?: string;
  align?: "left" | "center" | "right";
}

export interface DataTableProps<T> {
  columns: Column<T>[];
  data: T[];
  isLoading?: boolean;
  emptyTitle?: string;
  emptyDescription?: string;
  searchPlaceholder?: string;
  searchValue?: string;
  onSearchChange?: (val: string) => void;
  // Pagination
  currentPage?: number;
  totalPages?: number;
  totalItems?: number;
  pageSize?: number;
  onPageChange?: (page: number) => void;
  onPageSizeChange?: (size: number) => void;
  // Sorting
  sortColumn?: string;
  sortDirection?: "asc" | "desc";
  onSortChange?: (column: string, direction: "asc" | "desc") => void;
  className?: string;
  actions?: ReactNode;
  onRowClick?: (row: T) => void;
}

export function DataTable<T extends Record<string, any>>({
  columns,
  data,
  isLoading = false,
  emptyTitle = "No records found",
  emptyDescription = "There are no entries matching your current filters.",
  searchPlaceholder = "Search records...",
  searchValue,
  onSearchChange,
  currentPage = 1,
  totalPages = 1,
  totalItems,
  pageSize = 10,
  onPageChange,
  onPageSizeChange,
  sortColumn,
  sortDirection,
  onSortChange,
  className,
  actions,
  onRowClick,
}: DataTableProps<T>) {
  const [internalSearch, setInternalSearch] = useState("");
  const isSearchControlled = searchValue !== undefined;
  const currentSearch = isSearchControlled ? searchValue : internalSearch;

  const handleSearchChange = (val: string) => {
    if (!isSearchControlled) setInternalSearch(val);
    onSearchChange?.(val);
  };

  const handleHeaderClick = (col: Column<T>) => {
    if (!col.sortable || !onSortChange) return;
    if (sortColumn === col.key) {
      onSortChange(col.key, sortDirection === "asc" ? "desc" : "asc");
    } else {
      onSortChange(col.key, "asc");
    }
  };

  return (
    <div className={cn("space-y-4", className)}>
      {/* Table Toolbar (Search + Actions) */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
        {onSearchChange !== undefined || !isSearchControlled ? (
          <div className="relative max-w-sm w-full">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-ink-subtle" />
            <input
              type="text"
              value={currentSearch}
              onChange={(e) => handleSearchChange(e.target.value)}
              placeholder={searchPlaceholder}
              className="w-full rounded-lg border border-line-strong bg-white pl-9 pr-3 py-1.5 text-[13px] text-ink placeholder:text-ink-subtle focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/10 transition-colors duration-100"
            />
          </div>
        ) : (
          <div />
        )}
        {actions && <div className="flex items-center gap-2">{actions}</div>}
      </div>

      {/* Main Table Container */}
      <div className="overflow-hidden rounded-xl border border-line bg-white">
        <div className="overflow-x-auto">
          <table className="min-w-full text-left border-separate border-spacing-0 text-[13px] tabular-nums">
            <thead>
              <tr className="bg-surface-muted text-ink-muted font-semibold uppercase tracking-[0.03em] text-[11px]">
                {columns.map((col) => {
                  const isSorted = sortColumn === col.key;
                  const isActionsCol = col.key === "actions";
                  return (
                    <th
                      key={col.key}
                      onClick={() => handleHeaderClick(col)}
                      className={cn(
                        "py-3.5 px-4 select-none border-b border-line",
                        col.sortable &&
                          "cursor-pointer hover:bg-surface-muted/80 transition-colors",
                        col.align === "right" && "text-right",
                        col.align === "center" && "text-center",
                        isActionsCol &&
                          "sticky right-0 bg-surface-muted z-10 border-l border-line-strong/60",
                        col.className
                      )}
                    >
                      <div
                        className={cn(
                          "inline-flex items-center gap-1.5",
                          col.align === "right" && "justify-end",
                          col.align === "center" && "justify-center"
                        )}
                      >
                        <span>{col.header}</span>
                        {col.sortable && (
                          <span className="text-ink-subtle">
                            {isSorted ? (
                              sortDirection === "asc" ? (
                                <ArrowUp className="w-3.5 h-3.5 text-primary" />
                              ) : (
                                <ArrowDown className="w-3.5 h-3.5 text-primary" />
                              )
                            ) : (
                              <ArrowUpDown className="w-3 h-3 text-ink-subtle" />
                            )}
                          </span>
                        )}
                      </div>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody className="divide-y divide-line text-ink">
              {isLoading ? (
                Array.from({ length: pageSize > 5 ? 5 : pageSize }).map((_, idx) => (
                  <SkeletonTableRow key={idx} columns={columns.length} />
                ))
              ) : data.length === 0 ? (
                <tr>
                  <td colSpan={columns.length} className="py-12 px-4">
                    <EmptyState title={emptyTitle} description={emptyDescription} />
                  </td>
                </tr>
              ) : (
                data.map((row, rowIdx) => (
                  <tr
                    key={row.id || rowIdx}
                    onClick={(e) => {
                      const target = e.target as HTMLElement;
                      if (target.closest("button, a, input, select, textarea")) return;
                      onRowClick?.(row);
                    }}
                    className={cn(
                      "group hover:bg-canvas transition-colors duration-100",
                      onRowClick && "cursor-pointer"
                    )}
                  >
                    {columns.map((col) => {
                      const isActionsCol = col.key === "actions";
                      return (
                        <td
                          key={col.key}
                          className={cn(
                            "py-3.5 px-4 text-ink border-b border-line",
                            col.align === "right" && "text-right",
                            col.align === "center" && "text-center",
                            isActionsCol &&
                              "sticky right-0 bg-white group-hover:bg-canvas z-10 border-l border-line",
                            col.className
                          )}
                        >
                          {col.render ? col.render(row) : row[col.key] ?? "—"}
                        </td>
                      );
                    })}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Footer */}
        {totalPages > 1 && onPageChange && (
          <div className="flex flex-col sm:flex-row items-center justify-between gap-3 px-4 py-3 border-t border-line bg-surface-muted/30 text-xs text-ink">
            <div>
              {totalItems !== undefined ? (
                <span>
                  Showing{" "}
                  <span className="font-semibold text-ink">
                    {Math.min(totalItems, (currentPage - 1) * pageSize + 1)}
                  </span>{" "}
                  to{" "}
                  <span className="font-semibold text-ink">
                    {Math.min(totalItems, currentPage * pageSize)}
                  </span>{" "}
                  of <span className="font-semibold text-ink">{totalItems}</span> entries
                </span>
              ) : (
                <span>
                  Page <span className="font-semibold text-ink">{currentPage}</span> of{" "}
                  <span className="font-semibold text-ink">{totalPages}</span>
                </span>
              )}
            </div>

            <div className="flex items-center gap-3">
              {onPageSizeChange && (
                <select
                  value={pageSize}
                  onChange={(e) => onPageSizeChange(Number(e.target.value))}
                  className="px-2 py-1 text-xs rounded-lg border border-line-strong bg-white font-medium text-ink focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/10"
                  aria-label="Items per page"
                >
                  <option value={10}>10 per page</option>
                  <option value={25}>25 per page</option>
                  <option value={50}>50 per page</option>
                </select>
              )}
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={currentPage <= 1 || isLoading}
                  onClick={() => onPageChange(currentPage - 1)}
                  className="p-1.5 rounded-lg border border-line-strong bg-white hover:bg-surface-muted/60 disabled:opacity-40 disabled:cursor-not-allowed transition-colors duration-100"
                  aria-label="Previous Page"
                >
                  <ChevronLeft className="w-4 h-4 text-ink-muted" />
                </button>
                <span className="px-3 py-1 text-xs font-semibold text-ink bg-white border border-line-strong rounded-lg tabular-nums">
                  {currentPage} / {totalPages}
                </span>
                <button
                  type="button"
                  disabled={currentPage >= totalPages || isLoading}
                  onClick={() => onPageChange(currentPage + 1)}
                  className="p-1.5 rounded-lg border border-line-strong bg-white hover:bg-surface-muted/60 disabled:opacity-40 disabled:cursor-not-allowed transition-colors duration-100"
                  aria-label="Next Page"
                >
                  <ChevronRight className="w-4 h-4 text-ink-muted" />
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
