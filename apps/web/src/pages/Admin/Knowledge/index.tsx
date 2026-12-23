import { useState } from "react";
import { AdminKnowledgePage } from "@components/page/AdminKnowledgePage";
import { useKnowledge, useKnowledgeSearch } from "@apiQuery/query/admin";
import {
  useDeleteKnowledge,
  useSyncKnowledge,
  useUploadKnowledge,
} from "@apiQuery/mutation/admin";
import { errorCode, errorMessage, errorText } from "@utils/errors";
import { loadFailure } from "../load-failure";

export const AdminKnowledgeContainer = () => {
  const knowledge = useKnowledge();
  const sync = useSyncKnowledge();
  const upload = useUploadKnowledge();
  const remove = useDeleteKnowledge();
  const [query, setQuery] = useState("");
  const search = useKnowledgeSearch(query);

  return (
    <AdminKnowledgePage
      overview={knowledge.data}
      loading={knowledge.isLoading}
      loadFailure={loadFailure(knowledge)}
      onSync={(force) => sync.mutate(force)}
      syncPending={sync.isPending}
      syncError={sync.isError ? errorMessage(sync.error) : undefined}
      onUpload={(file, category) => upload.mutate({ file, category })}
      uploadPending={upload.isPending}
      uploadError={
        upload.isError
          ? errorText(errorCode(upload.error) ?? "")
          : remove.isError
            ? errorMessage(remove.error, "Nu am putut șterge materialul.")
            : undefined
      }
      uploaded={upload.data?.title}
      onDelete={(id) => remove.mutate(id)}
      deletePending={remove.isPending}
      searchQuery={query}
      onSearch={setQuery}
      searchResults={search.data}
      searchLoading={search.isFetching}
    />
  );
};
