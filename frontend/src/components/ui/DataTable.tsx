'use client';

import React, { useMemo, useState } from 'react';
import { ArrowUpDown } from 'lucide-react';

export interface DataTableColumn<T> {
  key: string;
  header: string;
  align?: 'left' | 'right';
  sortValue?: (row: T) => string | number;
  render: (row: T) => React.ReactNode;
}

export function DataTable<T>({
  rows,
  columns,
  rowKey,
  emptyText = 'No records to display.',
  onRowClick,
}: {
  rows: T[];
  columns: DataTableColumn<T>[];
  rowKey: (row: T) => string | number;
  emptyText?: string;
  onRowClick?: (row: T) => void;
}) {
  const [sortCol, setSortCol] = useState<string | null>(null);
  const [sortAsc, setSortAsc] = useState(true);

  const sorted = useMemo(() => {
    if (!sortCol) return rows;
    const col = columns.find((c) => c.key === sortCol);
    if (!col?.sortValue) return rows;
    const val = col.sortValue;
    return [...rows].sort((a, b) => {
      const va = val(a);
      const vb = val(b);
      if (va < vb) return sortAsc ? -1 : 1;
      if (va > vb) return sortAsc ? 1 : -1;
      return 0;
    });
  }, [rows, columns, sortCol, sortAsc]);

  if (rows.length === 0) {
    return (
      <div className="rounded-xl border border-ops-border bg-ops-elevated/40 p-6 text-center text-xs text-ops-muted">
        {emptyText}
      </div>
    );
  }

  return (
    <div className="overflow-x-auto rounded-xl border border-ops-border">
      <table className="w-full text-left text-xs">
        <thead className="bg-ops-elevated text-[11px] font-bold uppercase tracking-wider text-ops-muted">
          <tr>
            {columns.map((col) => (
              <th
                key={col.key}
                scope="col"
                className={`px-3.5 py-2.5 ${col.align === 'right' ? 'text-right' : ''}`}
              >
                {col.sortValue ? (
                  <button
                    type="button"
                    onClick={() => {
                      if (sortCol === col.key) setSortAsc((a) => !a);
                      else {
                        setSortCol(col.key);
                        setSortAsc(true);
                      }
                    }}
                    className="inline-flex items-center gap-1 hover:text-ops-text"
                  >
                    <span>{col.header}</span>
                    <ArrowUpDown className="h-3 w-3 opacity-65" />
                  </button>
                ) : (
                  col.header
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-ops-border bg-ops-surface">
          {sorted.map((row) => (
            <tr
              key={rowKey(row)}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
              className={onRowClick ? 'cursor-pointer hover:bg-ops-elevated/60 transition-colors' : ''}
            >
              {columns.map((col) => (
                <td
                  key={col.key}
                  className={`px-3.5 py-2.5 align-middle ${col.align === 'right' ? 'text-right' : ''}`}
                >
                  {col.render(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
