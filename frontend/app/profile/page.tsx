'use client'

import {
  getMyOrganisationsUsersMeOrganisationsGetOptions,
  getUserUsersMeGetOptions,
  getUserUsersMeGetQueryKey,
  listTranscriptionsTranscriptionsGetQueryKey,
  updateDataRetentionUsersDataRetentionPatchMutation,
  updateDisplayNameUsersDisplayNamePatchMutation,
} from '@/lib/client/@tanstack/react-query.gen'
import { useGovukModule } from '@/hooks/use-govuk-module'
import { useLowerOfOrgAndPersonalDataRetention } from '@/hooks/useLowerOfOrgAndPersonalDataRetention'
import { RETENTION_DAY_OPTIONS } from '@/lib/retention-options'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import { useRef, useState } from 'react'
import Link from 'next/link'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'

type ProfileForm = {
  displayName: string
  dataRetention: 'none' | `${number}`
}

export default function ProfilePage() {
  const { data: user } = useQuery({ ...getUserUsersMeGetOptions() })
  const { data: organisations } = useQuery({
    ...getMyOrganisationsUsersMeOrganisationsGetOptions(),
  })
  const [isEditing, setIsEditing] = useState(false)
  const { dataRetentionDays, availableOrgRetentionDays } =
    useLowerOfOrgAndPersonalDataRetention()
  const organisation = organisations?.orgs ? organisations.orgs[0] : null
  // Department-managed accounts cannot change their own retention period.
  const isBusinessAndTrade =
    !!user?.email &&
    user.email.toLowerCase().endsWith('@businessandtrade.gov.uk')

  const form = useForm<ProfileForm>()
  const radiosRef = useRef<HTMLDivElement>(null)
  useGovukModule(radiosRef, 'Radios')

  const resetToUser = () => {
    if (!user) return
    form.reset({
      displayName: user.display_name,
      dataRetention: dataRetentionDays ? `${dataRetentionDays}` : 'none',
    })
  }

  const startEditing = () => {
    resetToUser()
    setIsEditing(true)
  }

  const queryClient = useQueryClient()
  const { mutateAsync: patchDisplayName, isPending: isSavingName } =
    useMutation(updateDisplayNameUsersDisplayNamePatchMutation())
  const { mutateAsync: patchDataRetention, isPending: isSavingRetention } =
    useMutation(updateDataRetentionUsersDataRetentionPatchMutation())

  const handleSave = form.handleSubmit(async (data) => {
    try {
      await Promise.all([
        patchDisplayName({ body: { display_name: data.displayName.trim() } }),
        // Retention is centrally managed for department-managed accounts.
        ...(isBusinessAndTrade || !form.formState.dirtyFields.dataRetention
          ? []
          : [
              patchDataRetention({
                body: {
                  data_retention_days:
                    data.dataRetention === 'none'
                      ? null
                      : Number(data.dataRetention),
                },
              }),
            ]),
      ])
      await queryClient.invalidateQueries({
        queryKey: getUserUsersMeGetQueryKey(),
      })
      await queryClient.invalidateQueries({
        queryKey: listTranscriptionsTranscriptionsGetQueryKey(),
      })
      toast.success('Changes saved!', { position: 'top-center' })
      setIsEditing(false)
    } catch {
      // keep edit mode open so changes are not lost
      toast.error('Could not save changes. Try again.')
    }
  })
  const isSaving = isSavingName || isSavingRetention

  return (
    <div className="flex min-h-full flex-col">
      <div className="govuk-!-padding-top-4 shrink-0 border-b border-(--govuk-border-colour) bg-white">
        <div className="govuk-width-container flex justify-end">
          <div className="govuk-button-group govuk-!-margin-bottom-0">
            {isEditing ? (
              <>
                <button
                  className="govuk-button govuk-button--secondary"
                  onClick={() => setIsEditing(false)}
                >
                  Discard
                </button>
                <button
                  className="govuk-button"
                  onClick={handleSave}
                  disabled={isSaving}
                >
                  Save
                </button>
              </>
            ) : (
              <button className="govuk-button" onClick={startEditing}>
                Edit profile
              </button>
            )}
          </div>
        </div>
      </div>
      <div className={`flex-1 ${isEditing ? 'bg-[#f3f3f3]' : ''}`}>
        <div className="govuk-width-container govuk-main-wrapper">
          <div className="govuk-grid-row">
            <div className="govuk-grid-column-two-thirds-from-desktop">
              <h1 className="govuk-heading-l" id="your-account-title">
                Your account
              </h1>
              <p className="govuk-body">
                <Link href="/profile/api-tokens" className="govuk-link">
                  Manage API tokens
                </Link>
              </p>
              {user ? (
                <>
                  {isEditing ? (
                    <>
                      <form onSubmit={handleSave}>
                        <div
                          className={`govuk-form-group ${form.formState.errors.displayName ? 'govuk-form-group--error' : ''}`}
                        >
                          <label
                            className="govuk-label govuk-label--s"
                            htmlFor="display-name"
                          >
                            Name
                          </label>
                          <p className="govuk-hint" id="display-name-hint">
                            This is for display purposes only.
                          </p>
                          {form.formState.errors.displayName && (
                            <p
                              className="govuk-error-message"
                              id="display-name-error"
                            >
                              <span className="govuk-visually-hidden">
                                Error:
                              </span>{' '}
                              {form.formState.errors.displayName.message}
                            </p>
                          )}
                          <input
                            id="display-name"
                            className={`govuk-input bg-white ${form.formState.errors.displayName ? 'govuk-input--error' : ''}`}
                            type="text"
                            maxLength={100}
                            aria-invalid={
                              form.formState.errors.displayName
                                ? true
                                : undefined
                            }
                            aria-describedby={
                              form.formState.errors.displayName
                                ? 'display-name-error'
                                : undefined
                            }
                            {...form.register('displayName', {
                              required: 'Enter a name',
                            })}
                          />
                        </div>

                        <div className="govuk-form-group">
                          <p className="govuk-label govuk-label--s govuk-!-margin-bottom-1">
                            Email
                          </p>
                          <p className="govuk-hint" id="email-hint">
                            You cannot change this
                          </p>
                          <p className="govuk-body break-all">{user.email}</p>
                        </div>

                        {organisation && (
                          <div className="govuk-form-group">
                            <p className="govuk-label govuk-label--s govuk-!-margin-bottom-1">
                              Organisation
                            </p>

                            {organisation.roles.includes(
                              'permissions_admin'
                            ) ? (
                              <p className="govuk-hint">
                                To edit changes for the organisation, go to the{' '}
                                <Link
                                  href={`/organisation`}
                                  className="govuk-link"
                                >
                                  organisation settings
                                </Link>
                                .
                              </p>
                            ) : (
                              <p className="govuk-hint">
                                You cannot change this. If you believe you are
                                in the wrong organisation, please{' '}
                                <Link href="/contact" className="govuk-link">
                                  contact us
                                </Link>
                                .
                              </p>
                            )}
                            <p className="govuk-body govuk-!-margin-bottom-0 break-all">
                              {organisation.name}
                            </p>
                          </div>
                        )}

                        {isBusinessAndTrade ? (
                          <div className="govuk-form-group">
                            <p className="govuk-label govuk-label--s govuk-!-margin-bottom-1">
                              Data retention period
                            </p>
                            <p className="govuk-hint govuk-!-margin-bottom-0">
                              This has been set by your department and cannot be
                              changed
                            </p>
                          </div>
                        ) : (
                          <div className="govuk-form-group">
                            <p className="govuk-label govuk-label--s govuk-!-margin-bottom-1">
                              Data retention period
                            </p>
                            <fieldset
                              className="govuk-fieldset"
                              aria-describedby="dataRetention-hint"
                            >
                              <div
                                id="dataRetention-hint"
                                className="govuk-hint"
                              >
                                After this period the transcriptions, minutes
                                and audio recording will be permanently deleted.
                                {availableOrgRetentionDays !== null && (
                                  <>
                                    {` Your organisation has set a maximum data retention period of ${availableOrgRetentionDays} day${availableOrgRetentionDays > 1 ? 's' : ''}.`}
                                  </>
                                )}
                              </div>
                              <div
                                ref={radiosRef}
                                className="govuk-radios govuk-radios--small"
                                data-module="govuk-radios"
                              >
                                {availableOrgRetentionDays === null && (
                                  <div className="govuk-radios__item">
                                    <input
                                      className="govuk-radios__input"
                                      id="keep-indefinitely"
                                      type="radio"
                                      value="none"
                                      {...form.register('dataRetention')}
                                    />
                                    <label
                                      className="govuk-label govuk-radios__label before:bg-white!"
                                      htmlFor="keep-indefinitely"
                                    >
                                      Keep indefinitely
                                    </label>
                                  </div>
                                )}
                                {RETENTION_DAY_OPTIONS.filter(
                                  (option) =>
                                    availableOrgRetentionDays === null ||
                                    option.days <= availableOrgRetentionDays
                                ).map((option) => (
                                  <div
                                    key={option.id}
                                    className="govuk-radios__item"
                                  >
                                    <input
                                      className="govuk-radios__input"
                                      id={option.id}
                                      type="radio"
                                      value={`${option.days}`}
                                      {...form.register('dataRetention')}
                                    />
                                    <label
                                      className="govuk-label govuk-radios__label before:bg-white!"
                                      htmlFor={option.id}
                                    >
                                      {option.label}
                                    </label>
                                  </div>
                                ))}
                              </div>
                            </fieldset>
                          </div>
                        )}
                      </form>
                    </>
                  ) : (
                    <>
                      {organisation &&
                      organisation.roles.includes('permissions_admin') ? (
                        <p className="govuk-body">
                          To view settings for your organisation, go to{' '}
                          <Link href={`/organisation`} className="govuk-link">
                            your organisation settings
                          </Link>
                        </p>
                      ) : (
                        <></>
                      )}
                      <table
                        className="govuk-table govuk-table--subtle"
                        aria-labelledby="your-account-title"
                      >
                        <tbody className="govuk-table__body">
                          <tr className="govuk-table__row">
                            <th
                              scope="row"
                              className="govuk-table__header align-middle!"
                            >
                              Name
                            </th>
                            <td className="govuk-table__cell">
                              {user.display_name}
                            </td>
                          </tr>
                          <tr className="govuk-table__row">
                            <th
                              scope="row"
                              className="govuk-table__header align-middle!"
                            >
                              Email
                            </th>
                            <td className="govuk-table__cell break-all">
                              {user.email}
                            </td>
                          </tr>
                          {organisation ? (
                            <tr className="govuk-table__row">
                              <th
                                scope="row"
                                className="govuk-table__header align-middle!"
                              >
                                Organisation
                              </th>
                              <td className="govuk-table__cell break-all">
                                {organisation.name}
                              </td>
                            </tr>
                          ) : (
                            <></>
                          )}
                          <tr className="govuk-table__row">
                            <th
                              scope="row"
                              className="govuk-table__header align-middle!"
                            >
                              Data retention period
                            </th>
                            <td className="govuk-table__cell">
                              {' '}
                              Transcriptions will be{' '}
                              {dataRetentionDays ? (
                                <>
                                  deleted after {dataRetentionDays} day
                                  {dataRetentionDays > 1 ? 's' : ''}
                                </>
                              ) : (
                                <>kept indefinitely</>
                              )}
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </>
                  )}
                </>
              ) : (
                <div className="flex items-center gap-2">
                  <Loader2 className="animate-spin" />
                  <p className="govuk-body govuk-!-margin-bottom-0">
                    Loading...
                  </p>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
