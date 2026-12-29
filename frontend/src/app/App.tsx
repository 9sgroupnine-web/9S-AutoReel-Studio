import { useState } from "react";
import {
  Clapperboard,
  Film,
  Settings,
} from "lucide-react";
import appIcon from "../assets/app-icon.png";
import { APP_BRAND_NAME, APP_SUBTITLE } from "../shared/brand";
import { SystemOverview } from "../features/system";
import { ContentWarehouseModule } from "../features/content";
import { MediaStudioModule } from "../features/media";
import { useAppUpdater } from "../features/updater/useAppUpdater";
import { UpdateNotificationBanner } from "../features/updater/components/UpdateNotificationBanner";
import { UpdateSidebarFooter } from "../features/updater/components/UpdateSidebarFooter";

type NavItemId = "content" | "media" | "system";

interface NavItem {
  id: NavItemId;
  label: string;
  icon: React.ReactNode;
}

const NAV_ITEMS: NavItem[] = [
  {
    id: "content",
    label: "Content",
    icon: <Clapperboard className="h-4 w-4" />,
  },
  {
    id: "media",
    label: "Media Studio",
    icon: <Film className="h-4 w-4" />,
  },
  {
    id: "system",
    label: "Cài đặt",
    icon: <Settings className="h-4 w-4" />,
  },
];

export function App() {
  const updater = useAppUpdater();
  const [activeNav, setActiveNav] = useState<NavItemId>("content");

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-zinc-950 text-zinc-100">
      <aside className="flex w-64 shrink-0 flex-col border-r border-zinc-800/80 bg-zinc-950 p-4">
        <div className="flex items-center gap-2.5 px-2 py-2">
          <img
            src={appIcon}
            alt={APP_BRAND_NAME}
            className="h-9 w-9 shrink-0 rounded-lg object-contain shadow-sm"
          />
          <div>
            <div className="text-sm font-semibold text-white">{APP_BRAND_NAME}</div>
            <div className="text-[11px] text-zinc-500">{APP_SUBTITLE}</div>
          </div>
        </div>

        <nav className="mt-6 flex-1 space-y-1">
          {NAV_ITEMS.map((item) => {
            const selected = item.id === activeNav;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveNav(item.id)}
                className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-sm transition ${
                  selected
                    ? "bg-indigo-600/15 font-medium text-indigo-300"
                    : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  {item.icon}
                  <span>{item.label}</span>
                </span>
              </button>
            );
          })}
        </nav>

        <div className="space-y-2.5">
          <UpdateSidebarFooter
            status={updater.status}
            onCheck={updater.checkForUpdates}
            onDownload={updater.downloadUpdate}
            onQuitAndInstall={updater.quitAndInstall}
          />
        </div>
      </aside>

      <main className="flex-1 overflow-y-auto p-6 lg:p-8">
        {activeNav === "system" ? (
          <SystemOverview updater={updater} />
        ) : activeNav === "content" ? (
          <ContentWarehouseModule />
        ) : (
          <MediaStudioModule
            onOpenContentTab={() => setActiveNav("content")}
            onOpenSettingsTab={() => setActiveNav("system")}
          />
        )}
      </main>

      <UpdateNotificationBanner
        status={updater.status}
        onDownload={updater.downloadUpdate}
        onQuitAndInstall={updater.quitAndInstall}
        onRetryCheck={updater.checkForUpdates}
      />
    </div>
  );
}
