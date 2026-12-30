import { useMemo } from 'react';
import { Bar, BarChart, CartesianGrid, XAxis, YAxis, ReferenceLine } from 'recharts';
import { Clock } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '@/components/ui/card';
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
} from '@/components/ui/chart';

const chartConfig = {
  hours: {
    label: 'Scheduled Shift Hours',
    color: 'hsl(var(--chart-1))',
  },
};

const DAYS_ORDER = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

export default function CaregiverHoursChart({ schedules = [] }) {
  const chartData = useMemo(() => {
    const totals = { Mon: 0, Tue: 0, Wed: 0, Thu: 0, Fri: 0, Sat: 0, Sun: 0 };
    (schedules || []).forEach((s) => {
      const key = String(s.day_of_week || s.day || '').slice(0, 3);
      if (!(key in totals)) return;
      let hrs = 0;
      if (s.hours !== undefined && s.hours !== null) {
        hrs = Number(s.hours) || 0;
      } else if (s.start_time && s.end_time) {
        const [sh, sm] = String(s.start_time).split(':').map(Number);
        const [eh, em] = String(s.end_time).split(':').map(Number);
        hrs = Math.max(0, (eh * 60 + em - (sh * 60 + sm)) / 60);
      }
      totals[key] += hrs;
    });
    return DAYS_ORDER.map((day) => ({ day, hours: Number(totals[day].toFixed(1)) }));
  }, [schedules]);

  const totalWeeklyHours = Number(
    chartData.reduce((acc, curr) => acc + curr.hours, 0).toFixed(1)
  );

  return (
    <Card className="border-slate-200">
      <CardHeader className="p-4 pb-2 border-b border-slate-100 flex flex-row items-center justify-between space-y-0">
        <div>
          <CardTitle className="text-sm font-semibold text-slate-900 flex items-center gap-2">
            <Clock className="h-4 w-4 text-emerald-600" />
            Weekly Care Schedule & Hours
          </CardTitle>
          <CardDescription className="text-xs text-slate-500">
            Confirmed client visits for the current week ({totalWeeklyHours} hrs total)
          </CardDescription>
        </div>
        <span className="text-xs font-semibold px-2 py-0.5 rounded-md bg-emerald-50 text-emerald-700 border border-emerald-200">
          {totalWeeklyHours}h / wk
        </span>
      </CardHeader>
      <CardContent className="p-4 pt-4">
        {totalWeeklyHours === 0 ? (
          <div className="h-56 flex items-center justify-center text-center px-6 rounded-lg border border-dashed border-slate-200 bg-slate-50/60">
            <div>
              <p className="text-sm font-medium text-slate-700 m-0">
                No shifts scheduled yet
              </p>
              <p className="text-xs text-slate-500 mt-1 mb-0">
                Confirmed client assignments and weekly hours will appear here once scheduled by your coordinator.
              </p>
            </div>
          </div>
        ) : (
          <ChartContainer config={chartConfig} className="h-56 w-full">
            <BarChart data={chartData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
              <CartesianGrid vertical={false} strokeDasharray="3 3" className="stroke-slate-200" />
              <XAxis
                dataKey="day"
                tickLine={false}
                axisLine={false}
                tickMargin={8}
                className="text-slate-500 text-xs font-medium"
              />
              <YAxis
                tickLine={false}
                axisLine={false}
                tickMargin={8}
                className="text-slate-500 text-xs"
                domain={[0, 'auto']}
              />
              <ReferenceLine y={8} stroke="#ea580c" strokeDasharray="3 3" label={{ value: '8h', fill: '#ea580c', fontSize: 10, position: 'insideTopRight' }} />
              <ChartTooltip
                content={
                  <ChartTooltipContent
                    indicator="dot"
                    formatter={(val) => (
                      <span className="font-semibold text-slate-900">{val} hours</span>
                    )}
                  />
                }
              />
              <Bar
                dataKey="hours"
                fill="var(--color-hours)"
                radius={[4, 4, 0, 0]}
              />
            </BarChart>
          </ChartContainer>
        )}
      </CardContent>
    </Card>
  );
}
