import { Area, AreaChart, CartesianGrid, XAxis, YAxis } from 'recharts';
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '@/components/ui/card';
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  ChartLegend,
  ChartLegendContent,
} from '@/components/ui/chart';

const chartConfig = {
  referrals: {
    label: 'Client Intakes & Referrals',
    color: 'hsl(var(--chart-1))',
  },
  applications: {
    label: 'Caregiver Applications',
    color: 'hsl(var(--chart-2))',
  },
};

export default function AdminOperationsChart({ selectedState = 'all', trends = [] }) {
  const chartData = Array.isArray(trends) ? trends : [];
  const hasActivity = chartData.some(
    (point) => (point.referrals || 0) > 0 || (point.applications || 0) > 0
  );

  return (
    <Card className="border-slate-200">
      <CardHeader className="p-5 pb-2">
        <div className="flex items-center justify-between">
          <div>
            <CardTitle className="text-base font-bold text-slate-900">
              Admission & Recruitment Trajectory
            </CardTitle>
            <CardDescription className="text-xs text-slate-500">
              6-month trend comparing new client referrals against caregiver applications
            </CardDescription>
          </div>
          <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 uppercase tracking-wide">
            {selectedState === 'all' ? 'All States' : selectedState}
          </span>
        </div>
      </CardHeader>
      <CardContent className="p-5 pt-3">
        {!hasActivity ? (
          <div className="h-64 flex items-center justify-center text-center px-6 rounded-lg border border-dashed border-slate-200 bg-slate-50/60">
            <div>
              <p className="text-sm font-medium text-slate-700 m-0">
                No referral or application activity yet
              </p>
              <p className="text-xs text-slate-500 mt-1 mb-0">
                Live 6-month trends will appear here as referrals and caregiver applications are submitted.
              </p>
            </div>
          </div>
        ) : (
          <ChartContainer config={chartConfig} className="h-64 w-full">
            <AreaChart data={chartData} margin={{ top: 10, right: 12, left: -16, bottom: 0 }}>
              <defs>
                <linearGradient id="fillReferrals" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="var(--color-referrals)" stopOpacity={0.4} />
                  <stop offset="95%" stopColor="var(--color-referrals)" stopOpacity={0.02} />
                </linearGradient>
                <linearGradient id="fillApplications" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="var(--color-applications)" stopOpacity={0.4} />
                  <stop offset="95%" stopColor="var(--color-applications)" stopOpacity={0.02} />
                </linearGradient>
              </defs>
              <CartesianGrid vertical={false} strokeDasharray="3 3" className="stroke-slate-200" />
              <XAxis
                dataKey="month"
                tickLine={false}
                axisLine={false}
                tickMargin={8}
                className="text-slate-500 text-xs"
              />
              <YAxis
                tickLine={false}
                axisLine={false}
                tickMargin={8}
                className="text-slate-500 text-xs"
                allowDecimals={false}
              />
              <ChartTooltip content={<ChartTooltipContent indicator="dot" />} />
              <ChartLegend content={<ChartLegendContent />} />
              <Area
                type="monotone"
                dataKey="referrals"
                stroke="var(--color-referrals)"
                strokeWidth={2}
                fill="url(#fillReferrals)"
              />
              <Area
                type="monotone"
                dataKey="applications"
                stroke="var(--color-applications)"
                strokeWidth={2}
                fill="url(#fillApplications)"
              />
            </AreaChart>
          </ChartContainer>
        )}
      </CardContent>
    </Card>
  );
}
