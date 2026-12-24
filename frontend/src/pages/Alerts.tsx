import { useState } from 'react';
import { Bell } from 'lucide-react';
import { useAlerts } from '@/api/hooks';
import type { AlertsQuery } from '@/api/endpoints';
import { AlertRow, LoadError, PageSpinner } from '@/components/domain';
import { Card, EmptyState, PageHeader, Pagination, Segmented } from '@/components/ui';

const PAGE_SIZE = 20;
type StatusFilter = 'open' | 'acknowledged' | 'all';
type TypeFilter = 'all' | 'deterioration_high' | 'readmission_flag';

export default function Alerts() {
  const [status, setStatus] = useState<StatusFilter>('open');
  const [type, setType] = useState<TypeFilter>('all');
  const [page, setPage] = useState(1);

  const query: AlertsQuery = { page, page_size: PAGE_SIZE };
  if (status !== 'all') query.status = status;
  if (type !== 'all') query.alert_type = type;
  const { data, error, isLoading, refetch } = useAlerts(query, true);

  const change = <T,>(set: (v: T) => void) => (v: T) => {
    set(v);
    setPage(1);
  };

  return (
    <div className="space-y-5">
      <PageHeader title="Alerts" subtitle="An alert is raised when a deterioration risk enters the High band (once per episode: after an alert, the stay needs 6 hours out of High before the next one), and when a discharged patient's readmission score is above the screening cut-off." />
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 p-4 sm:p-5">
          <Segmented items={[{ id: 'open', label: 'Open' }, { id: 'acknowledged', label: 'Acknowledged' }, { id: 'all', label: 'All' }]} value={status} onChange={change(setStatus)} />
          <Segmented items={[{ id: 'all', label: 'All types' }, { id: 'deterioration_high', label: 'Deterioration' }, { id: 'readmission_flag', label: 'Readmission' }]} value={type} onChange={change(setType)} />
          <span className="ml-auto text-xs text-slate-500" data-testid="alert-total">{data ? `${data.total} ${data.total === 1 ? 'alert' : 'alerts'}` : ''}</span>
        </div>
        {isLoading ? (
          <PageSpinner />
        ) : error ? (
          <div className="p-4"><LoadError error={error} onRetry={() => void refetch()} /></div>
        ) : data && data.items.length ? (
          <>
            <div className="divide-y divide-slate-100 border-t border-slate-100">
              {data.items.map((a) => (
                <AlertRow key={a.alert_id} alert={a} />
              ))}
            </div>
            <div className="border-t border-slate-100 px-4 py-3 sm:px-5">
              <Pagination page={data.page} pageCount={Math.max(1, Math.ceil(data.total / data.page_size))} total={data.total} pageSize={data.page_size} onPage={setPage} />
            </div>
          </>
        ) : (
          <EmptyState icon={<Bell className="h-6 w-6" />} title={status === 'open' ? 'No open alerts' : 'No alerts match'} description={status === 'open' ? 'Nothing is waiting. New alerts appear here as the replay moves or measurements are entered.' : 'Try another filter.'} />
        )}
      </Card>
    </div>
  );
}
