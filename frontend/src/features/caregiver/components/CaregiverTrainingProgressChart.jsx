import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, XAxis, YAxis, Cell } from 'recharts';
import { GraduationCap } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '@/components/ui/card';
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
} from '@/components/ui/chart';

const chartConfig = {
  completion: {
    label: 'Completion %',
    color: 'hsl(var(--chart-1))',
  },
};

const PALETTE = ['#16a34a', '#0d9488', '#0284c7', '#f59e0b', '#6366f1'];

export default function CaregiverTrainingProgressChart({ courses = [], documents = [] }) {
  const chartData = useMemo(() => {
    const items = [];
    (courses || []).forEach((course, idx) => {
      const label = course.name || course.title || `Module ${idx + 1}`;
      const status = course.enrollment_status || 'not_started';
      const score = status === 'completed' ? 100 : status === 'in_progress' ? 50 : 0;
      items.push({
        module: label.length > 20 ? `${label.slice(0, 18)}…` : label,
        score,
        status: status.replace('_', ' '),
        fill: PALETTE[idx % PALETTE.length],
      });
    });

    const cpr = (documents || []).find(
      (d) =>
        d.document_type?.toLowerCase().includes('cpr') ||
        d.document_types?.name?.toLowerCase().includes('cpr')
    );
    if (cpr) {
      const cprStatus = cpr.status || 'pending_review';
      const score = cprStatus === 'approved' ? 100 : cprStatus === 'pending_review' ? 50 : 0;
      items.push({
        module: 'CPR Certificate',
        score,
        status: cprStatus.replace('_', ' '),
        fill: cprStatus === 'approved' ? '#16a34a' : '#f59e0b',
      });
    }

    return items;
  }, [courses, documents]);

  return (
    <Card className="border-slate-200">
      <CardHeader className="p-4 pb-2 border-b border-slate-100 flex flex-row items-center justify-between space-y-0">
        <div>
          <CardTitle className="text-sm font-semibold text-slate-900 flex items-center gap-2">
            <GraduationCap className="h-4 w-4 text-emerald-600" />
            Compliance & Training Modules
          </CardTitle>
          <CardDescription className="text-xs text-slate-500">
            Live status of your enrolled in-service courses and CPR credential
          </CardDescription>
        </div>
        <span className="text-xs font-semibold px-2 py-0.5 rounded-md bg-emerald-50 text-emerald-700 border border-emerald-200">
          State Mandated
        </span>
      </CardHeader>
      <CardContent className="p-4 pt-4">
        {chartData.length === 0 ? (
          <div className="h-56 flex items-center justify-center text-center px-6 rounded-lg border border-dashed border-slate-200 bg-slate-50/60">
            <div>
              <p className="text-sm font-medium text-slate-700 m-0">
                No training enrollments yet
              </p>
              <p className="text-xs text-slate-500 mt-1 mb-2">
                Enroll in required in-service modules to track your completion progress here.
              </p>
              <Link
                to="/caregiver/training"
                className="text-xs font-semibold text-emerald-700 hover:underline"
              >
                Browse Training Courses →
              </Link>
            </div>
          </div>
        ) : (
          <ChartContainer config={chartConfig} className="h-56 w-full">
            <BarChart
              data={chartData}
              layout="vertical"
              margin={{ top: 10, right: 20, left: 10, bottom: 0 }}
            >
              <CartesianGrid horizontal={false} strokeDasharray="3 3" className="stroke-slate-200" />
              <XAxis
                type="number"
                domain={[0, 100]}
                tickLine={false}
                axisLine={false}
                tickMargin={8}
                tickFormatter={(v) => `${v}%`}
                className="text-slate-500 text-xs"
              />
              <YAxis
                type="category"
                dataKey="module"
                tickLine={false}
                axisLine={false}
                tickMargin={8}
                className="text-slate-700 text-xs font-medium"
                width={120}
              />
              <ChartTooltip
                content={
                  <ChartTooltipContent
                    indicator="dot"
                    formatter={(val, name, item) => (
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-slate-900">{val}%</span>
                        <span className="text-slate-500 capitalize">({item.payload.status})</span>
                      </div>
                    )}
                  />
                }
              />
              <Bar dataKey="score" radius={[0, 4, 4, 0]}>
                {chartData.map((entry, index) => (
                  <Cell key={`cell-${index}`} fill={entry.fill} />
                ))}
              </Bar>
            </BarChart>
          </ChartContainer>
        )}
      </CardContent>
    </Card>
  );
}
