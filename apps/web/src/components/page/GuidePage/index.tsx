import type { FC, ReactNode } from "react";
import { LuArrowLeft } from "react-icons/lu";
import { Button } from "@components/core/Button";
import { Card } from "@components/display/Card";
import { PageHeader } from "@components/layout/PageHeader";

const List: FC<{ items: ReactNode[] }> = ({ items }) => (
  <ul className="text-soft list-disc space-y-2 pl-5 text-sm leading-6">
    {items.map((item, i) => (
      <li key={i}>{item}</li>
    ))}
  </ul>
);

/** How the assistant works and where its limits are. */
export const GuidePage: FC<{ onBack: () => void; isStaff: boolean }> = ({
  onBack,
  isStaff,
}) => (
  <div className="text-primary min-h-full">
    <PageHeader
      title="Cum funcționează asistentul"
      subtitle="Ce știe, ce nu știe și cum primești răspunsuri bune"
      right={
        <Button className="gap-2" onClick={onBack}>
          <LuArrowLeft className="size-4" /> Înapoi
        </Button>
      }
    />
    <div className="mx-auto max-w-3xl space-y-4 p-4 sm:p-6">
      <Card theme="subtle" spacing="lg" title="Cu ce te ajută">
        <List
          items={[
            "Situații reale din salon: prețuri, salarii, angajate, cliente, organizare.",
            "Calcule pe cifrele tale: profit, prag de rentabilitate, comisioane, bonusuri.",
            "Texte gata de folosit: anunțuri, reguli, mesaje pentru cliente și ce să-i spui unei angajate.",
            "Lecțiile, temele și tabelele din program.",
          ]}
        />
      </Card>
      <Card theme="subtle" spacing="lg" title="Cum întrebi ca să te ajute">
        <List
          items={[
            "Spune situația și cifrele: „Încasează 9.000 lei, are salariu minim și vrea mai mult.”",
            "Răspunde la întrebările lui. Le pune când răspunsul depinde de situația ta.",
            "Poți înregistra un mesaj vocal sau poți atașa poze, capturi, Excel, Word, PowerPoint și PDF, până la 10 MB fiecare. Filmele nu sunt acceptate.",
            "Pentru un subiect nou, începe o conversație nouă.",
          ]}
        />
      </Card>
      <Card theme="subtle" spacing="lg" title="Ce nu face">
        <List
          items={[
            "Nu este Lore. Este un asistent AI care lucrează cu metoda și materialele ei și poate greși.",
            "Nu știe orarul grupei tale, termenele temelor și plățile. Pentru ele anunță echipa.",
            "Nu înlocuiește contabilul sau avocatul. Îți explică ideea și ce să îi întrebi.",
            "Nu îți spune nimic despre alte cursante.",
          ]}
        />
      </Card>
      <Card theme="subtle" spacing="lg" title="Când intră echipa">
        <List
          items={[
            "Când apeși „Vorbește cu echipa” sau ceri să vorbești cu cineva.",
            "Când ai o problemă de acces, de plată sau o nemulțumire.",
            "Cât timp un coleg este în conversație, asistentul nu răspunde.",
            "Echipa academiei poate vedea conversațiile, ca să te ajute. Nu trimite parole, date de card sau date personale ale altor persoane.",
          ]}
        />
      </Card>
      {isStaff && (
        <Card theme="subtle" spacing="lg" title="Pentru echipă">
          <List
            items={[
              "În Inbox poți dicta răspunsul: asistentul îl scrie, tu îl verifici și îl trimiți.",
              "„Salvează ca răspuns aprobat” îl învață pe asistent răspunsul pentru întrebări asemănătoare. Scoate întâi numele și datele personale.",
              "Un administrator poate porni din Setări verificarea răspunsurilor înainte să ajungă la cursante.",
              "Tot un administrator adaugă la Documente materiale noi și înregistrări audio, de exemplu răspunsurile vocale din grupuri.",
            ]}
          />
        </Card>
      )}
    </div>
  </div>
);
