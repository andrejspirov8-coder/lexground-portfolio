import { DocumentWorkspace } from "@/components/document-workspace";

export const dynamic = "force-dynamic";

export default async function Page({ params }: { params: Promise<{ docId: string }> }) {
  const { docId } = await params;
  return <DocumentWorkspace docId={docId} />;
}
