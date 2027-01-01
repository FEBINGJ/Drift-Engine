import { useSession } from "@/auth.tsx";
import { Card, CardHeader, PageHeader } from "@/components/ui.tsx";
import { ChangePassword } from "@/components/ChangePassword.tsx";
import { fmtTime } from "@/lib/format.ts";

export function Account() {
  const { me } = useSession();
  return (
    <>
      <PageHeader title="Account" subtitle="Your own sign-in as the platform owner." />
      <div className="grid gap-6 lg:grid-cols-[1fr_1.4fr]">
        <Card>
          <CardHeader title="Signed in as" />
          <dl className="space-y-4 px-5 py-4 text-sm">
            <div><dt className="text-xs text-slate-500">E-mail</dt><dd className="mt-0.5 font-medium text-slate-900">{me?.email}</dd></div>
            <div><dt className="text-xs text-slate-500">Role</dt><dd className="mt-0.5 font-medium text-slate-900">Platform owner</dd></div>
            <div><dt className="text-xs text-slate-500">Last sign-in</dt><dd className="mt-0.5 font-medium text-slate-900">{fmtTime(me?.last_login_at)}</dd></div>
          </dl>
        </Card>
        <Card>
          <CardHeader title="Change password" subtitle="Changing it signs you out everywhere else." />
          <div className="px-5 py-5"><ChangePassword /></div>
        </Card>
      </div>
    </>
  );
}
