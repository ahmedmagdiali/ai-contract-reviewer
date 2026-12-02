"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Info, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { ChatComposer } from "@/components/chat/chat-composer";
import { ChatMessageView } from "@/components/chat/chat-message";
import { StartChatButton } from "@/components/chat/start-chat-button";
import { StreamingMessage } from "@/components/chat/streaming-message";
import { QueryError } from "@/components/query-error";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useContract } from "@/features/contracts/hooks";
import { newClientMessageId, streamMessage } from "@/features/chat/api";
import { chatKeys, useConversation, useConversations, useDeleteConversation } from "@/features/chat/hooks";
import { ApiError } from "@/lib/api-client";
import { describeError } from "@/lib/errors";
import { formatDateTime, interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";
import type { Contract } from "@/types/api";

export default function ChatPage() {
  return (
    <Suspense fallback={<Skeleton className="h-[32rem] rounded-xl" />}>
      <ChatView />
    </Suspense>
  );
}

function ChatView() {
  const { t, dir, locale } = useI18n();
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const contract = useContract(id);
  const conversations = useConversations(id);
  const selected = searchParams.get("c") ?? conversations.data?.[0]?.id ?? null;
  const BackIcon = dir === "rtl" ? ArrowRight : ArrowLeft;
  const select = (conversationId: string | null) =>
    router.replace(conversationId ? `/contracts/${id}/chat?c=${conversationId}` : `/contracts/${id}/chat`);

  if (contract.isError) return <QueryError error={contract.error} onRetry={() => contract.refetch()} />;

  return (
    <>
      <Link href={`/contracts/${id}`} className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
        <BackIcon className="size-4" aria-hidden />
        {contract.data?.title ?? t.contract.backToList}
      </Link>
      <h1 className="mb-6 text-2xl font-semibold tracking-tight">{t.chat.title}</h1>

      {contract.isPending || conversations.isPending ? (
        <Skeleton className="h-[32rem] rounded-xl" />
      ) : conversations.isError ? (
        <QueryError error={conversations.error} onRetry={() => conversations.refetch()} />
      ) : (
        <div className="grid gap-4 lg:grid-cols-[16rem_minmax(0,1fr)]">
          <aside className="space-y-3">
            <StartChatButton contract={contract.data} onCreated={(c) => select(c.id)} className="w-full" />
            <nav aria-label={t.chat.chats} className="rounded-xl border bg-card p-1.5">
              {conversations.data.length === 0 ? (
                <p className="px-3 py-4 text-sm text-muted-foreground">{t.chat.noChats}</p>
              ) : (
                <ul className="space-y-0.5">
                  {conversations.data.map((conversation) => (
                    <li key={conversation.id}>
                      <button
                        type="button"
                        onClick={() => select(conversation.id)}
                        aria-current={conversation.id === selected ? "page" : undefined}
                        className={cn(
                          "w-full rounded-lg px-3 py-2 text-start text-sm hover:bg-muted",
                          conversation.id === selected && "bg-muted font-medium",
                        )}
                      >
                        <span className="block truncate" dir="auto">
                          {conversation.title || t.chat.newChat}
                        </span>
                        <span className="block text-xs text-muted-foreground">{formatDateTime(conversation.updated_at, locale)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </nav>
          </aside>

          {selected ? (
            <ConversationView
              key={selected}
              contract={contract.data}
              conversationId={selected}
              onDeleted={() => select(null)}
            />
          ) : (
            <div className="grid min-h-[28rem] place-items-center rounded-xl border bg-card p-8 text-center text-sm text-muted-foreground">
              {t.chat.selectChat}
            </div>
          )}
        </div>
      )}
    </>
  );
}

interface Outgoing {
  content: string;
  clientMessageId: string;
}

interface Inflight extends Outgoing {
  /** Answer text received so far (unverified). */
  text: string;
  /** Ids of the stored question and reply, once the server has recorded them. */
  userMessageId?: string;
  assistantMessageId?: string;
}

function ConversationView({ contract, conversationId, onDeleted }: { contract: Contract; conversationId: string; onDeleted: () => void }) {
  const { t } = useI18n();
  const conversation = useConversation(contract.id, conversationId);
  const remove = useDeleteConversation(contract.id);
  const queryClient = useQueryClient();
  const controller = useRef<AbortController | null>(null);
  const [inflight, setInflight] = useState<Inflight | null>(null);
  const [sending, setSending] = useState(false);
  const [networkFailed, setNetworkFailed] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);
  const messageCount = conversation.data?.messages.length ?? 0;

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [messageCount, inflight]);

  // Leaving the chat closes the stream, which stops generation on the server.
  useEffect(() => () => controller.current?.abort(), []);

  const refresh = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: chatKeys.detail(contract.id, conversationId) }),
      queryClient.invalidateQueries({ queryKey: chatKeys.list(contract.id) }),
    ]);

  async function submit(message: Outgoing) {
    const abort = new AbortController();
    controller.current = abort;
    setInflight({ ...message, text: "" });
    setNetworkFailed(false);
    setSending(true);
    try {
      await streamMessage(contract.id, conversationId, message.content, message.clientMessageId, {
        signal: abort.signal,
        onEvent: (event) => {
          if (event.type === "message") {
            const ids = { userMessageId: event.user_message.id, assistantMessageId: event.assistant_message.id };
            setInflight((current) => current && { ...current, ...ids });
          } else if (event.type === "delta") {
            setInflight((current) => current && { ...current, text: current.text + event.text });
          }
        },
      });
      // Show the stored, verified reply before removing the streamed text, so nothing flickers.
      await refresh();
      setInflight(null);
    } catch (error) {
      if (abort.signal.aborted) {
        await refresh();
        setInflight(null);
      } else if (error instanceof ApiError && error.status < 500 && error.code !== "chat_in_progress") {
        // Refused (limit, provider changed…): nothing was sent to the AI.
        setInflight(null);
        toast.error(describeError(error, t));
      } else {
        // Unknown outcome: keep the message and retry with the SAME id, so the server
        // returns the stored answer instead of answering (and charging) twice.
        setNetworkFailed(true);
        void refresh();
      }
    } finally {
      setSending(false);
      if (controller.current === abort) controller.current = null;
    }
  }

  if (conversation.isPending) return <Skeleton className="h-[32rem] rounded-xl" />;
  if (conversation.isError) return <QueryError error={conversation.error} onRetry={() => conversation.refetch()} />;

  const stored = conversation.data.messages;
  // After a dropped connection, the stored reply (polled while pending) takes over from the stream.
  const showInflight =
    inflight !== null && !(networkFailed && stored.some((m) => m.id === inflight.assistantMessageId));
  const messages = showInflight
    ? stored.filter((m) => m.id !== inflight.userMessageId && m.id !== inflight.assistantMessageId)
    : stored;
  const busy = sending || showInflight || messages.some((m) => m.status === "pending");

  return (
    <section className="flex min-h-[32rem] flex-col overflow-hidden rounded-xl border bg-card" aria-label={conversation.data.title || t.chat.title}>
      <header className="flex items-center gap-2 border-b px-4 py-2.5">
        <p className="flex min-w-0 flex-1 items-center gap-1.5 text-xs text-muted-foreground">
          <Info className="size-3.5 shrink-0" aria-hidden />
          <span className="truncate">
            {interpolate(t.chat.sentTo, { provider: conversation.data.provider_label, model: conversation.data.model })}
          </span>
        </p>
        <AlertDialog>
          <AlertDialogTrigger asChild>
            <Button variant="ghost" size="icon-sm" aria-label={t.chat.deleteChat} title={t.chat.deleteChat}>
              <Trash2 aria-hidden />
            </Button>
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>{t.chat.deleteTitle}</AlertDialogTitle>
              <AlertDialogDescription>{t.chat.deleteBody}</AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>{t.common.cancel}</AlertDialogCancel>
              <AlertDialogAction
                variant="destructive"
                onClick={(event) => {
                  event.preventDefault();
                  remove.mutate(conversationId, {
                    onSuccess: () => {
                      toast.success(t.chat.deleted);
                      onDeleted();
                    },
                    onError: (error) => toast.error(describeError(error, t)),
                  });
                }}
              >
                {t.chat.deleteChat}
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </header>

      <div className="flex-1 space-y-4 overflow-y-auto bg-muted/30 p-4" aria-live="polite">
        {messages.length === 0 && !showInflight ? (
          <div className="mx-auto max-w-lg py-12 text-center">
            <p className="font-medium">{t.chat.emptyTitle}</p>
            <p className="mt-1 text-sm text-muted-foreground">{t.chat.emptyBody}</p>
            <div className="mt-5 flex flex-wrap justify-center gap-2">
              {t.chat.suggestions.map((suggestion) => (
                <button
                  key={suggestion}
                  type="button"
                  disabled={busy}
                  onClick={() => submit({ content: suggestion, clientMessageId: newClientMessageId() })}
                  className="rounded-full border bg-background px-3 py-1.5 text-sm hover:bg-muted disabled:opacity-50"
                  dir="auto"
                >
                  {suggestion}
                </button>
              ))}
            </div>
          </div>
        ) : null}
        {messages.map((message, index) => (
          <ChatMessageView
            key={message.id}
            message={message}
            contractId={contract.id}
            onRetry={
              message.status === "failed" && index > 0 && messages[index - 1].role === "user" && !busy
                ? () => submit({ content: messages[index - 1].content, clientMessageId: newClientMessageId() })
                : undefined
            }
          />
        ))}
        {showInflight ? (
          <>
            <div className="flex justify-end">
              <p className="max-w-[85%] rounded-2xl rounded-ee-sm bg-primary/80 px-4 py-2.5 text-sm text-primary-foreground" dir="auto">
                {inflight.content}
              </p>
            </div>
            {networkFailed ? (
              <div role="alert" className="flex flex-wrap items-center gap-3 text-sm">
                <span className="text-destructive">{t.common.networkError}</span>
                <Button size="sm" variant="outline" onClick={() => submit(inflight)}>
                  {t.common.retry}
                </Button>
              </div>
            ) : (
              <StreamingMessage text={inflight.text} onStop={() => controller.current?.abort()} />
            )}
          </>
        ) : null}
        <div ref={bottom} />
      </div>

      <p className="border-t bg-card px-4 py-1.5 text-xs text-muted-foreground">{t.chat.disclaimer}</p>
      <ChatComposer
        disabled={busy}
        onSend={(content) => submit({ content, clientMessageId: newClientMessageId() })}
      />
    </section>
  );
}
