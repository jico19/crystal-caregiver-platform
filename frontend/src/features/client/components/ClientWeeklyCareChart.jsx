import { useMemo } from 'react';
import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from 'recharts';
import { Calendar } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '@/components/ui/card';
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
} from '@/components/ui/chart';

const chartConfig = {
  hours: {
    label: 'Care Coverage Hours',
    color: '#16a34a', // emerald-600
  },
};

export default function ClientWeeklyCareChart({ schedule = [] }) {
  const chartData = useMemo(() => {
    const daysOrder = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    const map = { Mon: 0, Tue: 0, Wed: 0, Thu: 0, Fri: 0, Sat: 0, Sun: 0 };

    if (!schedule || schedule.length === 0) {
      return daysOrder.map((d) => ({ day: d, hours: 0 }));
    }

    schedule.forEach((item) => {
      const rawDay = item.day_of_week || item.day || '';
      const dayKey = rawDay ? rawDay.slice(0, 3) : null;
      if (dayKey && map[dayKey] !== undefined) {
        let shiftDuration = 0;
        if (item.hours !== undefined && item.hours !== null) {
          shiftDuration = Number(item.hours);
        } else if (item.start_time && item.end_time) {
          const [sh, sm] = String(item.start_time).split(':').map(Number);
          const [eh, em] = String(item.end_time).split(':').map(Number);
          shiftDuration = Math.max(0, (eh * 60 + em - (sh * 60 + sm)) / 60);
        }
        map[dayKey] += shiftDuration;
      }
    });

    return daysOrder.map((d) => ({
      day: d,
      hours: Number(map[d].toFixed(1)),
    }));
  }, [schedule]);

  const totalWeeklyHours = Number(
    chartData.reduce((acc, c) => acc + c.hours, 0).toFixed(1)
  );

  return (
    <Card className="border-slate-200">
      <CardHeader className="p-4 pb-2 border-b border-slate-100 flex flex-row items-center justify-between space-y-0">
        <div>
          <CardTitle className="text-sm font-semibold text-slate-900 flex items-center gap-2">
            <Calendar className="h-4 w-4 text-emerald-600" />
            Weekly Care Coverage
          </CardTitle>
          <CardDescription className="text-xs text-slate-500">
            Caregiver staffing hours scheduled across this week
          </CardDescription>
        </div>
        <span className="text-xs font-semibold px-2 py-0.5 rounded-md bg-emerald-50 text-emerald-700 border border-emerald-200">
          {totalWeeklyHours} hrs / week
        </span>
      </CardHeader>
      <CardContent className="p-4 pt-4">
        {totalWeeklyHours === 0 ? (
          <div className="h-56 flex items-center justify-center text-center px-6 rounded-lg border border-dashed border-slate-200 bg-slate-50/60">
            <div>
              <p className="text-sm font-medium text-slate-700 m-0">
                No weekly shifts scheduled yet
              </p>
              <p className="text-xs text-slate-500 mt-1 mb-0">
                Once your care coordinator confirms shifts, your weekly hours will appear here.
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
              <ChartTooltip
                content={
                  <ChartTooltipContent
                    indicator="dot"
                    formatter={(val) => (
                      <span className="font-semibold text-slate-900">{val} hours of care</span>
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
