This website is to assist my business, NexTech Consulting LLC. to connect with potential clients who have submitted E-Rate Applications in order to receive IT related services and hardware. It should provide us with a practical list of potential clients and applications that have been submitted based on location, hardware and services requested, and application status (Application date, date when the application expires, etc.)

### WHAT "FINISHED" LOOKS LIKE ###
A Fortune-500 company quality webite that promotes functionality over flare. Functionality and responsiveness is paramount.
A public user should be able to do a "quick-query" of near-me applicants with the ability to easily investigate further if needed.

### QUESTIONS ###
It must accurately answer the following questions:
1) What applications have been submitted that are "near me" - "Near Me" in this context is a specific list of towns.
2) After the local list of applications has been displayed, the app should allow us to click on an application and see all relevant data related to that application (RFP Attachments, Application Date, Application Expired Date) - Here, I am giving you data points to include but they may be called something different in our database or in our files. Ask me for any clarification you need.

It should connect only as app_reader through APP_DATABASE_URL.
It must never show secrets. It must never show raw error tracers to the public. It must only connect as read-only, it must never modify the database.

### VISITOR INFORMATION ###
A public visitor should understand the purpose of this tool and where the data originates.


### CONTENT ###
The app should display a data freshness banner at the top of the screen, detailing the last successful data sync and the age of the current data, read from sync_runs.
The app should include at least two data views that answer the QUESTIONS section above.
The app should allow us to interact with the data at least once, such as a filter, selector, or search box that changes whats queried. The interacted value should operate as a query parameter, never pasted as SQL.
The app should include a friendly failure feature that articulates error codes as plain, human-friendly language, not a stack trace.
The app should enable caching with st.cache_data and a time-to-live (TTL) shorter than my sync interval. In the README, explain the TTL choice: too long shows stale data, too short hammers the database.
The app should never show the data the Milestone 1 ethics check said to keep private.
The app should never show contact information on the website.

### THEME AND STYLING ###
Use the logo 'Colored Nextech logo White Background Words to Right' to define website colors and styling.