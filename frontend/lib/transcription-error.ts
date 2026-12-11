export const NO_SPEECH_MESSAGE =
  'No speech detected. Please check that the recording is not silent and contains speech. If you think this is an error, please '

export const MALWARE_REJECTED_MESSAGE =
  'This upload was blocked because it did not pass our malware scan, it has not been processed and the file has been removed. If you think this is an error, please '

export function getTranscriptionErrorMessage(): string {
  return 'There was an internal server error. Please try again. If the issue persists, '
}
