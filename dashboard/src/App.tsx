import { Navigate, Route, Routes } from "react-router-dom";
import { useSession } from "@/auth.tsx";
import { PageSkeleton } from "@/components/ui.tsx";
import { AdminShell, OwnerShell } from "@/layout/Shell.tsx";
import { Login } from "@/pages/Login.tsx";
import { Activity } from "@/pages/Activity.tsx";
import { Help } from "@/pages/Help.tsx";
import { Overview } from "@/pages/admin/Overview.tsx";
import { AlertsPage } from "@/pages/admin/Alerts.tsx";
import { AlertDetail } from "@/pages/admin/AlertDetail.tsx";
import { UsersPage } from "@/pages/admin/Users.tsx";
import { UserProfile } from "@/pages/admin/UserProfile.tsx";
import { DataSources } from "@/pages/admin/DataSources.tsx";
import { UploadPage } from "@/pages/admin/Upload.tsx";
import { Reports } from "@/pages/admin/Reports.tsx";
import { Settings } from "@/pages/admin/Settings.tsx";
import { PlatformOverview } from "@/pages/owner/PlatformOverview.tsx";
import { Organisations } from "@/pages/owner/Organisations.tsx";
import { NewOrganisation } from "@/pages/owner/NewOrganisation.tsx";
import { OrgDetail } from "@/pages/owner/OrgDetail.tsx";
import { Federation } from "@/pages/owner/Federation.tsx";
import { Account } from "@/pages/owner/Account.tsx";

export default function App() {
  const { me, ready } = useSession();
  if (!ready) return <div className="p-8"><PageSkeleton /></div>;
  if (!me) return <Login />;

  if (me.role === "platform_owner") {
    return (
      <OwnerShell>
        <Routes>
          <Route path="/" element={<PlatformOverview />} />
          <Route path="/organisations" element={<Organisations />} />
          <Route path="/organisations/new" element={<NewOrganisation />} />
          <Route path="/organisations/:orgId" element={<OrgDetail />} />
          <Route path="/federation" element={<Federation />} />
          <Route path="/activity" element={<Activity />} />
          <Route path="/account" element={<Account />} />
          <Route path="/help" element={<Help />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </OwnerShell>
    );
  }
  return (
    <AdminShell>
      <Routes>
        <Route path="/" element={<Overview />} />
        <Route path="/alerts" element={<AlertsPage />} />
        <Route path="/alerts/:id" element={<AlertDetail />} />
        <Route path="/users" element={<UsersPage />} />
        <Route path="/users/:userId" element={<UserProfile />} />
        <Route path="/data-sources" element={<DataSources />} />
        <Route path="/data-sources/upload" element={<UploadPage />} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/activity" element={<Activity />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/help" element={<Help />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AdminShell>
  );
}
