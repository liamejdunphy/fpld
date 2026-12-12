import { Panel, Shell } from "@/components/Shell";
import { StaffNotes } from "@/components/Staff";
import { loadReview, loadStaffNotes } from "@/lib/brief";

export default function Board() {
  const review = loadReview();
  return (
    <Shell title="BOARD ROOM">
      <Panel title="FROM THE STAFF" tone="note"><StaffNotes notes={loadStaffNotes()} about="board" fallback="quant" /></Panel>
      <Panel title="BOARD REPORT">
        {review
          ? <pre className="report">{review}</pre>
          : <div className="empty">No board report on file. It is written after a gameweek's matches are all played.</div>}
        <div className="soft" style={{ marginTop: 10 }}>This is the review as the daily run writes it. It will become panels once the review is saved as data.</div>
      </Panel>
    </Shell>
  );
}
