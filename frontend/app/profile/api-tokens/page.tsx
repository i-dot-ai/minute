'use client'

import {
  createApiTokenUsersMeApiTokensPostMutation,
  listApiTokensUsersMeApiTokensGetOptions,
  listApiTokensUsersMeApiTokensGetQueryKey,
  revokeApiTokenUsersMeApiTokensTokenIdDeleteMutation,
} from '@/lib/client/@tanstack/react-query.gen'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import Link from 'next/link'
import { useState } from 'react'
import { useForm } from 'react-hook-form'

export default function ApiTokensPage() {
  const queryClient = useQueryClient()
  const tokens = useQuery(listApiTokensUsersMeApiTokensGetOptions())
  const [secret, setSecret] = useState<string | null>(null)
  const form = useForm<{ name: string }>()
  const refreshTokens = () =>
    queryClient.invalidateQueries({
      queryKey: listApiTokensUsersMeApiTokensGetQueryKey(),
    })
  const create = useMutation({
    ...createApiTokenUsersMeApiTokensPostMutation(),
    gcTime: 0,
    onSuccess: (data) => {
      setSecret(data.token)
      create.reset()
      form.reset()
      refreshTokens()
    },
  })
  const revoke = useMutation({
    ...revokeApiTokenUsersMeApiTokensTokenIdDeleteMutation(),
    onSuccess: () => {
      setSecret(null)
      refreshTokens()
    },
  })

  return (
    <div className="govuk-width-container govuk-main-wrapper">
      <Link href="/profile" className="govuk-back-link">
        Your account
      </Link>
      <h1 className="govuk-heading-l">API tokens</h1>
      <p className="govuk-body">
        Tokens let scripts use your Minute account without a browser. They have
        your permissions, including editing and deleting meetings, and expire
        after 30 days. Keep them secret and revoke them when no longer needed.
      </p>
      {(tokens.isError || create.isError || revoke.isError) && (
        <p className="govuk-error-message" role="alert">
          Could not manage API tokens. Please try again.
        </p>
      )}
      {secret && (
        <div className="govuk-inset-text" role="status">
          <p className="govuk-body" id="token-hint">
            Copy this token now. It will not be shown again.
          </p>
          <label className="govuk-label" htmlFor="new-api-token">
            New API token
          </label>
          <input
            id="new-api-token"
            className="govuk-input ph-no-capture sentry-mask"
            aria-describedby="token-hint"
            autoComplete="off"
            readOnly
            value={secret}
            onFocus={(event) => event.currentTarget.select()}
          />
          <button
            className="govuk-button govuk-button--secondary govuk-!-margin-top-3"
            onClick={() => setSecret(null)}
          >
            Hide token
          </button>
        </div>
      )}
      <form
        onSubmit={form.handleSubmit((body) => {
          setSecret(null)
          create.mutate({ body })
        })}
      >
        <div
          className={`govuk-form-group ${form.formState.errors.name ? 'govuk-form-group--error' : ''}`}
        >
          <label className="govuk-label govuk-label--s" htmlFor="token-name">
            Token name
          </label>
          <p className="govuk-hint" id="token-name-hint">
            For example, “Local script”.
          </p>
          {form.formState.errors.name && (
            <p
              className="govuk-error-message"
              id="token-name-error"
              role="alert"
            >
              Enter a token name
            </p>
          )}
          <input
            id="token-name"
            className="govuk-input govuk-input--width-20"
            maxLength={100}
            aria-invalid={!!form.formState.errors.name}
            aria-describedby={`token-name-hint${form.formState.errors.name ? ' token-name-error' : ''}`}
            {...form.register('name', { validate: (value) => !!value.trim() })}
          />
        </div>
        <button
          className="govuk-button"
          type="submit"
          disabled={create.isPending}
        >
          Create token
        </button>
      </form>
      <h2 className="govuk-heading-m" id="api-tokens-heading">
        Your tokens
      </h2>
      {tokens.isPending ? (
        <p className="govuk-body" role="status">
          Loading tokens…
        </p>
      ) : tokens.data?.length === 0 ? (
        <p className="govuk-body">You have no API tokens.</p>
      ) : (
        <table
          className="govuk-table govuk-table--subtle"
          aria-labelledby="api-tokens-heading"
        >
          <thead className="govuk-table__head sticky top-0 z-10 bg-white">
            <tr className="govuk-table__row">
              <th scope="col" className="govuk-table__header">
                Token name
              </th>
              <th
                scope="col"
                className="govuk-table__header hidden md:table-cell"
              >
                Date created
              </th>
              <th
                scope="col"
                className="govuk-table__header hidden md:table-cell"
              >
                Expiry date
              </th>
              <th scope="col" className="govuk-table__header">
                Actions
              </th>
            </tr>
          </thead>
          <tbody className="govuk-table__body">
            {tokens.data?.map((token) => {
              const created = new Date(token.created_datetime).toLocaleString(
                'en-GB',
                {
                  dateStyle: 'medium',
                  timeStyle: 'short',
                }
              )
              const expiry = new Date(token.expires_at).toLocaleString(
                'en-GB',
                {
                  dateStyle: 'medium',
                  timeStyle: 'short',
                }
              )

              return (
                <tr
                  key={token.id}
                  className="govuk-table__row hover:bg-[#f4f8fb]"
                >
                  <th
                    scope="row"
                    className="govuk-table__cell govuk-!-padding-right-1 w-full font-normal break-all"
                  >
                    {token.name}
                    <p className="govuk-body-s govuk-!-margin-bottom-0 govuk-!-margin-top-1 md:hidden">
                      Date created:{' '}
                      <time dateTime={token.created_datetime}>{created}</time>
                      <br />
                      Expiry date:{' '}
                      <time dateTime={token.expires_at}>{expiry}</time>
                    </p>
                  </th>
                  <td className="govuk-table__cell hidden whitespace-nowrap md:table-cell">
                    <time
                      className="govuk-body-s govuk-!-margin-0"
                      dateTime={token.created_datetime}
                    >
                      {created}
                    </time>
                  </td>
                  <td className="govuk-table__cell hidden whitespace-nowrap md:table-cell">
                    <time
                      className="govuk-body-s govuk-!-margin-0"
                      dateTime={token.expires_at}
                    >
                      {expiry}
                    </time>
                  </td>
                  <td className="govuk-table__cell govuk-!-padding-right-1 whitespace-nowrap">
                    <div className="flex items-center justify-end gap-2">
                      <button
                        type="button"
                        className={`govuk-link govuk-link--no-underline govuk-!-font-size-16 ${revoke.isPending ? 'pointer-events-none !text-gray-400' : 'link--warning hover:cursor-pointer'}`}
                        aria-label={`Revoke ${token.name}`}
                        disabled={revoke.isPending}
                        onClick={() =>
                          revoke.mutate({ path: { token_id: token.id } })
                        }
                      >
                        Revoke
                      </button>
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
    </div>
  )
}
