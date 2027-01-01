/**
 * RMG Data (RMG item 5): what the verification station needs to know.
 * Three tabs: UPCs, Pack Ratios, Client Settings (`components/rmg-data/`).
 * Styles, colors and sizes are only picked here, never created.
 * Needs `manage_rmg_data`; RMG warehouses only (module rmg_data).
 */
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import PageTransition from "@/components/PageTransition";
import Sidebar from "@/components/Sidebar";
import { ClientSettingsTab } from "@/components/rmg-data/ClientSettingsTab";
import { RatioTab } from "@/components/rmg-data/RatioTab";
import { UpcTab } from "@/components/rmg-data/UpcTab";
import { errorText } from "@/components/rmg-data/shared";
import { rmgDataApi, type RmgClientSettings, type RmgLists } from "@/lib/api";
import { useTranslation } from "@/hooks/useTranslation";

const RmgData = () => {
  const { t } = useTranslation();
  const [lists, setLists] = useState<RmgLists | null>(null);
  const [clients, setClients] = useState<RmgClientSettings[]>([]);

  useEffect(() => {
    Promise.all([rmgDataApi.lists(), rmgDataApi.clients()])
      .then(([l, c]) => { setLists(l); setClients(c); })
      .catch((e) => toast.error(errorText(e, t)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <PageTransition>
      <div className="min-h-screen bg-background flex">
        <Sidebar />
        <main className="flex-1 min-w-0 p-4 md:p-6">
          <h1 className="text-2xl font-bold mb-4">{t("rmgData")}</h1>
          {!lists ? (
            <div className="text-center py-8">{t("loading")}</div>
          ) : (
            <Tabs defaultValue="upcs">
              <TabsList>
                <TabsTrigger value="upcs">{t("rmgUpcs")}</TabsTrigger>
                <TabsTrigger value="ratios">{t("rmgPackRatios")}</TabsTrigger>
                <TabsTrigger value="clients">{t("rmgClientSettings")}</TabsTrigger>
              </TabsList>
              <TabsContent value="upcs"><UpcTab lists={lists} clients={clients} /></TabsContent>
              <TabsContent value="ratios"><RatioTab lists={lists} clients={clients} /></TabsContent>
              <TabsContent value="clients">
                <ClientSettingsTab clients={clients}
                  onSaved={(saved) => setClients((all) => all.map((c) => (c.id === saved.id ? saved : c)))} />
              </TabsContent>
            </Tabs>
          )}
        </main>
      </div>
    </PageTransition>
  );
};

export default RmgData;
