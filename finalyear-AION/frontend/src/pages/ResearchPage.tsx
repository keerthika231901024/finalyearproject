import ResearchWorkflow from "../components/ResearchWorkflow";
import { Card, PageHeader } from "../components/ui";

export default function ResearchPage() {
  return (
    <div className="space-y-4">
      <PageHeader title="Research & Documents"
        subtitle="AION searches Wikipedia, scholarly indexes (OpenAlex, arXiv) and the public web, rejects off-topic sources, and writes an IEEE-style paper (PDF or Word) in which every source sentence carries its citation." />
      <div className="grid gap-4 xl:grid-cols-[1.3fr_1fr]">
        <Card><ResearchWorkflow /></Card>
        <Card title="What you can ask">
          <ul className="list-disc space-y-2 pl-5 text-xs text-slate-300">
            <li><b>Review paper:</b> “Research quantum computing and save the PDF on my desktop”</li>
            <li><b>Comparison paper:</b> “Compare electric cars and petrol cars” - adds a Comparative Analysis section</li>
            <li><b>Word document:</b> “Research solar energy as a Word document in Documents”</li>
            <li><b>New folder:</b> “…save it in a new folder called Papers on the desktop”</li>
          </ul>
          <p className="mt-3 text-[11px] text-slate-400">Every paper includes a methodology section (which sources were searched, kept and rejected), a table of sources and a literature-review matrix.
            Sentences without a citation are AION's connecting text. Check the original sources before relying on any statement.</p>
        </Card>
      </div>
    </div>
  );
}
