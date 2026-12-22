
"use client";

import RichTextView from "@/components/shared/RichTextView";

type Props = {
  descripcion: string | null | undefined;
};

export default function DescripcionPanel({ descripcion }: Props) {
  return (
    <section>
      <h3>Descripción de la solicitud</h3>

      {descripcion?.trim() ? (
        <RichTextView html={descripcion} />
      ) : (
        <p>No hay una descripción registrada para esta solicitud.</p>
      )}
    </section>
  );
}
