import { WorkflowWorkspace } from "@/components/workflow-workspace";

export const dynamic = "force-dynamic";

export default async function Page({ params }: { params: Promise<{ runId: string }> }) {
  const { runId } = await params;
  return <WorkflowWorkspace runId={runId} />;
}
