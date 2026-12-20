import { redirect } from "next/navigation";

// „IJP Dokumente" ist im Dokumentenservice aufgegangen – alte Links weiterleiten.
export default function LegacyIJPDocumentsPage() {
  redirect("/admin/dokumente?tab=arbeitgeber");
}
