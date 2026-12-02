"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { chatApi } from "./api";

export const chatKeys = {
  list: (contractId: string) => ["chat", contractId, "list"] as const,
  detail: (contractId: string, conversationId: string) => ["chat", contractId, "detail", conversationId] as const,
};

export function useConversations(contractId: string) {
  return useQuery({ queryKey: chatKeys.list(contractId), queryFn: () => chatApi.list(contractId) });
}

export function useConversation(contractId: string, conversationId: string | null) {
  return useQuery({
    queryKey: chatKeys.detail(contractId, conversationId ?? ""),
    queryFn: () => chatApi.get(contractId, conversationId as string),
    enabled: Boolean(conversationId),
    // A reply being written in another tab, or whose stream was interrupted, shows up when stored.
    refetchInterval: (query) => (query.state.data?.messages.some((m) => m.status === "pending") ? 2000 : false),
  });
}

export function useCreateConversation(contractId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => chatApi.create(contractId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: chatKeys.list(contractId) }),
  });
}

export function useDeleteConversation(contractId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (conversationId: string) => chatApi.remove(contractId, conversationId),
    onSuccess: (_, conversationId) => {
      queryClient.removeQueries({ queryKey: chatKeys.detail(contractId, conversationId) });
      return queryClient.invalidateQueries({ queryKey: chatKeys.list(contractId) });
    },
  });
}
