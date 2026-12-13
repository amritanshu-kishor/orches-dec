import { ProcessingPage } from "@/features/processing/ProcessingPage";
import { Navigate, createBrowserRouter } from "react-router-dom";
import { AppLayout } from "@/components/layout/AppLayout";
import { CampaignExplorerPage } from "@/features/campaign-explorer/CampaignExplorerPage";
import { DecisionWorkbenchPage } from "@/features/decision-workbench/DecisionWorkbenchPage";
import { OverviewPage } from "@/features/overview/OverviewPage";
import { RunsEvaluationsPage } from "@/features/runs-evaluations/RunsEvaluationsPage";

export const router = createBrowserRouter([
  {
    path: "/",
    element: <AppLayout />,
    children: [
      { index: true, element: <OverviewPage /> },
      { path: "processing", element: <ProcessingPage /> },
      { path: "workbench", element: <DecisionWorkbenchPage /> },
      { path: "campaigns", element: <CampaignExplorerPage /> },
      { path: "runs", element: <RunsEvaluationsPage /> },
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
]);
