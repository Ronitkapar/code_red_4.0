# Presenting ArogyaDesk

Open [Voice desk](http://localhost:3000/console) in Chrome or Edge. The demo uses a simulated hospital and in-app WhatsApp messages. Use only fictional information.

**Before presenting**, check for **Connected**. For a clean run, choose **Reset demo** on a disposable demo database. Confirming this ends active calls and replaces all shared demo records. The demo calendar uses the fixed dates provided by the seed.

## 1. Register a patient and book a visit

1. Choose **New booking** for Ramesh. Press **Play all** to let the script run, or **Start call** for manual control.
2. For manual playback, play **Find a slot** and **Register patient**. Play **Change the time** while the receptionist is still speaking. The transcript marks the interruption. Finish with **Confirm booking**.
3. Open **Live monitor** from the call. Check the masked transcript, the booking tool in **Activity** and the response breakdown in **Timing**.
4. Open **WhatsApp** for Ramesh. Show the token, directions and document checklist. Press **Confirm** and watch the journey change to **Pre-visit**.
5. Use the call banner to return to **Voice desk**. Press **End call** before selecting another scenario.

## 2. Reschedule and fill the freed slot

1. Select **Reschedule** for Anita. Play **Move the appointment** to request a move from 10 AM to 4 PM and ask about her lab report. Look for the approved policy reference in the response.
2. Play **Check queue status**. In **OPD operations**, find the offered slot under **Waitlist**. Open the linked WhatsApp thread to show the offer to Priya.
3. Return to the voice desk and end the call.

## 3. Hand off an urgent call

1. Select **Urgent handoff** and play **Request urgent help**.
2. Open **Review** on the handoff alert. Read the summary and expand the reason for more detail.
3. Press **Take over call**. Show the change to staff control. Add an optional resolution note and choose whether to return the session to the AI before pressing **Resolve handoff**.
4. Return to the voice desk and end the call.

## 4. Demonstrate recovery and review evidence

1. Turn on **Simulate a hospital system timeout** in **OPD operations**. Select **Service disruption** and play **Check availability**. Show how the receptionist responds when it cannot verify a slot.
2. Turn the timeout off. Choose **Delay 30 min** beside Dr. Meera Rao and show the notice to the affected patient. Return to the call and play **Ask about a delay**.
3. End the call and clear the delay. Send a follow-up for an unclaimed report or offer rebooking for a missed visit. Inspect the resulting WhatsApp message.
4. Filter **Audit log** to inspect what happened. In **Evaluations**, select **Run full suite** to run all 55 cases on isolated data. Check the report source, open individual results and export the JSON if needed. The saved offline and Gemini reports are separate from the latest run.

**Audio fallback** — Mute the call to step through the script silently. Switch off **Play caller audio** to skip only the patient clips. Microphone input is optional. On phones, open the navigation menu for the guide and voice settings.
