"""What fixed rules notice of a changed meaning, and which rewording they leave alone. All sentences are made up."""

import pytest

from howlwriter.review.statements import _stem, compare_statements, pair_up

# Each line: before, after, the kind of the finding.
CHANGED = {
    "numbers": [
        ("The restore took 40 minutes.", "The restore took 14 minutes.", "number_removed"),
        ("Twelve of the sites were closed.", "Twenty of the sites were closed.", "number_added"),
        ("The fee rose from $2 million to $3 million.", "The fee rose from $3 million to $2 million.", "sides_swapped"),
        ("The trial had 12 clinics and 40 schools.", "The trial had 40 clinics and 12 schools.", "sides_swapped"),
        ("The gate opened in March and the hall in May.", "The gate opened in May and the hall in March.", "sides_swapped"),
        ("Take one tablet with water.", "Take two tablets with water.", "number_added"),
        ("She came third in the final.", "She came second in the final.", "number_removed"),
        ("The shop sold twice as many bikes.", "The shop sold three times as many bikes.", "number_removed"),
        ("Three of the five pumps failed.", "Two of the five pumps failed.", "number_removed"),  # and no sum
        ("Of the 63 letters 9 are long, and 14% are in French.", "Of the 63 letters 9 are long, and 15% are in French.",
         "number_added"),
        ("Okafor (2021) counted 12 clinics and 40 schools.", "Okafor (2021) counted 40 clinics and 12 schools.",
         "sides_swapped"),
        ("Traffic on port 443 is encrypted with TLS 1.3.",
         "Traffic on port 443 is encrypted with TLS 1.2.", "number_added"),
        ("Take one tablet in the morning and two at night.",
         "Take two tablets in the morning and two at night.", "number_added"),
        ("Of the 63 letters 9 are long, and 80% are in French.", "Of the 63 letters, 9 are long.", "number_removed"),
        ("Of the 200 letters, 50 came back, 25 of them empty.", "Of the 200 letters, 50 came back.", "number_removed"),
        ("From 1998 to 2000, 99% of the trains were on time.",
         "From 1998 to 2000, 100% of the trains were on time.", "number_added"),
        ("The tour takes 3 hours and covers 5 km.",
         "The tour takes 3 hours, covers 5 km and costs $8.", "number_added"),
        ("From 1998 to 2000, the trains were on time.",
         "From 1998 to 2000, 100% of the trains were on time.", "number_added"),
        ("The app scores 7/10.", "The app scores 9/10.", "number_added"),
        ("The gate was shut on 07/01/2018.", "The gate was shut on 05/04/2018.", "name_added"),
        ("Forward the ports 80/443.", "Forward the ports 80/445.", "number_added"),
        ("A ticket costs $3 and is good for 5 stops.",
         "A ticket costs $3 and is good for 5 stops and 8 people.", "number_added"),
        ("Of 800 letters, 0 came back.", "Of 800 letters, 0 came back, and 5% were empty.", "number_added"),
        ("The first case was found in May, and now there are five cases.",
         "The first case was found in May, there were four in June, and now there are five cases.", "number_added"),
        ("More than 90 people left, and one death was reported.",
         "More than 90 people left, and 30 homes were lost.", "number_removed"),
    ],
    "units": [
        ("Give the patient 5 mg of the drug.", "Give the patient 5 g of the drug.", "number_removed"),
        ("The archive holds 30 GB of photos.", "The archive holds 30 TB of photos.", "number_added"),
        ("The rate fell by 2 percentage points.", "The rate fell by 2 percent.", "number_removed"),
        ("The pump moves 40 litres per minute.", "The pump moves 40 litres per hour.", "number_unit_changed"),
        ("The logs are copied hourly.", "The logs are copied weekly.", "number_unit_changed"),
    ],
    "who says it": [
        ("According to the report, sales grew.", "Sales grew.", "attribution_removed"),
        ("Critics say that the plan is too expensive.", "Officials say that the plan is too expensive.",
         "attribution_changed"),
        ("The bridge is unsafe.", "Engineers claim the bridge is unsafe.", "attribution_added"),
        ("Rehearsed plans work better (Lee, 2024).", "Rehearsed plans work better.", "attribution_removed"),
        ("In my view, the new logo looks cheap.", "The new logo looks cheap.", "attribution_removed"),
        ("The new logo looks cheap.", "I think the new logo looks cheap.", "attribution_added"),
        ("Quell found that naps help.", "Quell's student found that naps help.", "attribution_changed"),
        ("Okafor argues that small teams are faster.",
         "Lindqvist argues that small teams are faster.", "attribution_changed"),
        ("Ann says that the pump is old.",
         "Ann says that the pump is old, and the council confirmed that it leaks.", "attribution_added"),
    ],
    "names and terms": [
        ("The village lies in Norway.", "The village lies in Sweden.", "name_added"),
        ("The patch closes CVE-2021-44228.", "The patch closes CVE-2021-45046.", "name_removed"),
        ("Upgrade the library to 2.17.0 first.", "Upgrade the library to 2.16.0 first.", "name_added"),
        ("Set `max_size` in the file.", "Set `min_size` in the file.", "name_added"),
        ("The tool encrypts the backups.", "The tool hashes the backups.", "opposite"),
        ("The patient has hypertension.", "The patient has hypotension.", "opposite"),
        ("DNS fails first.", "DHCP fails first.", "name_added"),
        ("Ann Lee met Bo Berg.", "Ann Lee met Cy Berg.", "name_added"),
        ("visit the museum in Oslo", "visit the museum in Rome", "name_added"),
        ("The US team won the cup.", "The EU team won the cup.", "name_added"),
        ("Return the parcel unopened.", "Return the parcel opened.", "opposite"),
        ("Quote order PO-77315 on every note.", "Quote order PO-77351 on every note.", "name_added"),
    ],
    "how sure it is": [
        ("The change may reduce the cost.", "The change reduces the cost.", "hedge_removed"),
        ("The leak comes from the roof.", "The leak probably comes from the roof.", "hedge_added"),
        ("The talks will probably fail.", "The talks could possibly fail.", "hedge_changed"),
        ("The council will vote on Tuesday.", "The council may vote on Tuesday.", "obligation_changed"),
        ("Prices will rise in May.", "Prices may rise in May.", "hedge_added"),
        ("It is unlikely that the bridge will reopen.", "It is likely that the bridge will reopen.", "negation_removed"),
        ("The filter removes dust.", "The filter always removes dust.", "certainty_added"),
        ("The bridge is about 300 metres long.", "The bridge is 300 metres long.", "hedge_removed"),
    ],
    "opinions": [
        ("The committee praised the draft.", "The committee criticized the draft.", "opposite"),
        ("I found the lecture excellent.", "I found the lecture dull.", "opposite"),
        ("I think the museum should stay free.", "The director thinks the museum should stay free.",
         "attribution_changed"),
        ("The museum bought the map from a collector.", "The museum sold the map to a collector.", "opposite"),
        ("I prefer paper lists to apps.", "I prefer apps to paper lists.", "sides_swapped"),
    ],
    "negation": [
        ("The clause does not cover floods.", "The clause covers floods.", "negation_removed"),
        ("The service retries failed requests.", "The service never retries failed requests.", "negation_added"),
        ("The strike is legal.", "The strike is illegal.", "opposite"),
        ("Dogs are allowed in the park.", "Dogs are not allowed in the park.", "negation_added"),
        ("Guests may not smoke.", "Guests may smoke.", "negation_removed"),
        ("The court approved the merger.", "The court rejected the merger.", "opposite"),
        ("The vaccine is less effective in older people.", "The vaccine is more effective in older people.", "opposite"),
        ("Ticket prices went up last year.", "Ticket prices went down last year.", "opposite"),
        ("The plan does not have a budget.", "The plan has a budget.", "negation_removed"),
        ("The guards sign the log, the drivers do not.", "The guards sign the log, the drivers do too.", "negation_removed"),
        ("The valve is not open during the test.", "The valve is not closed during the test.", "opposite"),
        ("The operator understood the alarm.", "The operator misunderstood the alarm.", "opposite"),
        ("The parts are compatible, so no one has to adjust them.", "The parts are incompatible, so no one has to adjust them.",
         "opposite"),
        ("The shop opens at nine and does not deliver.",
         "The shop opens at nine, closes at five and delivers.", "negation_removed"),
        ("The parcel left the depot without being weighed.",
         "The parcel was weighed before it left the depot.", "negation_removed"),
        ("Do not restart the router unless the light is red.",
         "Do not restart the router while the light is red.", "negation_removed"),
        ("The editorial praises the new hospital.",
         "The new hospital comes in for criticism in the editorial.", "opposite"),
        ("Residents can park here.", "Parking here is forbidden.", "obligation_changed"),
        ("The plant does not supply the town.", "The plant supplies the town.", "negation_removed"),
        ("The team does not rely on luck.", "The team relies on luck.", "negation_removed"),
        ("Staff may park here.", "There is a ban on parking here for staff.", "opposite"),
    ],
    "how many": [
        ("Most patients recovered within a week.", "All patients recovered within a week.", "amount_changed"),
        ("Only managers can approve refunds.", "Managers can approve refunds.", "amount_removed"),
        ("Keep the logs for at least 90 days.", "Keep the logs for at most 90 days.", "amount_changed"),
        ("Every lamp except the red one works.", "Every lamp works.", "amount_removed"),
        ("One party has to sign the lease.", "Both parties have to sign the lease.", "amount_changed"),
        ("New customers get a discount.", "All customers get a discount.", "amount_changed"),
        ("The kit has a pump and a hose.", "The kit has a pump or a hose.", "condition_changed"),
        ("Only the auditor reads the report.", "The auditor reads only the report.", "amount_changed"),
        ("The museum is closed on Mondays.", "The museum is only closed on Mondays.", "amount_added"),
        ("We may give new customers a discount.", "We may give all customers a discount.", "amount_changed"),
        ("Both pumps failed.", "One of the pumps failed.", "amount_changed"),
        ("Staff must read only the report.", "Only staff must read the report.", "amount_changed"),
        ("Every day, only the auditor reads the report.",
         "Every day, the auditor reads only the report.", "amount_changed"),
    ],
    "conditions": [
        ("The deposit is returned if the keys are handed in.", "The deposit is returned.", "condition_removed"),
        ("The alarm rings.", "The alarm rings when the window breaks.", "condition_added"),
        ("The pump starts only if the tank is full.", "The pump starts even if the tank is full.", "condition_changed"),
        ("Wear gloves when you handle the acid.", "Wear gloves before you handle the acid.", "condition_changed"),
        ("Wear gloves before you handle the acid.", "Wear gloves when you handle the acid.", "condition_changed"),
        ("The alarm rings when the door is open.", "The alarm rings.", "condition_removed"),
        ("We moved 45 services without any interruption.", "We moved 45 services.", "condition_removed"),
        ("You can leave if you are done and the room is clean.", "You can leave if you are done or the room is clean.",
         "condition_changed"),
    ],
    "what comes first": [
        ("Back up the data before you update the server.", "Update the server before you back up the data.",
         "order_changed"),
        ("The shop closed before the storm.", "The shop closed after the storm.", "order_changed"),
        ("Submit the form by 3 May.", "Submit the form after 3 May.", "order_changed"),
    ],
    "causes": [
        ("Stress is linked to poor sleep.", "Stress causes poor sleep.", "causal_escalation"),
        ("Prices rose after the merger.", "Prices rose because of the merger.", "causal_escalation"),
        ("The leak caused the outage.", "The outage caused the leak.", "cause_changed"),
        ("The road was closed because of the flood.", "The road was closed despite the flood.", "cause_changed"),
        ("The train was late, so we took a taxi.", "The train was late, but we took a taxi.", "cause_changed"),
        ("Because the sensor was dirty, the readings were wrong.",
         "Because the readings were wrong, the sensor was dirty.", "cause_changed"),
        ("Therefore, the pump failed.", "The pump failed because of the frost.", "causal_escalation"),
    ],
    "obligations": [
        ("Staff must report every incident.", "Staff should report every incident.", "obligation_changed"),
        ("Visitors may take photos.", "Visitors must take photos.", "obligation_changed"),
        ("Suppliers must deliver on Friday.", "Suppliers will deliver on Friday.", "obligation_changed"),
        ("Residents can apply for a refund.", "Residents will apply for a refund.", "obligation_changed"),
        ("We will deliver on Friday.", "We can deliver on Friday.", "obligation_changed"),
        ("The training is optional.", "The training is mandatory.", "obligation_changed"),
        ("Drivers must wear a helmet on site.", "Drivers wear a helmet on site.", "obligation_removed"),
        ("Staff must report every incident.", "Staff report every incident.", "obligation_removed"),
        ("Water must be boiled before use.", "Water is boiled before use.", "obligation_removed"),
        ("The team reviews the logs.", "The team must review the logs.", "obligation_added"),
        ("Tenants shall not sublet the flat.",
         "It is preferable that tenants do not sublet the flat.", "obligation_changed"),
        ("Water is boiled before use.", "Water must be boiled before use.", "obligation_added"),
        ("Engines must idle for a minute.", "Engines idle for a minute.", "obligation_removed"),
        ("Staff must report a lost badge.", "Staff may report a lost badge.", "obligation_changed"),
        ("The gate is not new, but staff must not open it.",
         "The gate is not new, but staff may open it.", "obligation_changed"),
        ("Staff must lock the door. Guests must lock the gate.",
         "Staff should lock the door. Guests should lock the gate.", "obligation_changed"),
    ],
    "who does it": [
        ("The nurse signed the form.", "The surgeon signed the form.", "people_changed"),
        ("I tested the valves.", "The plumber tested the valves.", "people_changed"),
        ("I was wrong about the cause.", "The mechanic was wrong about the cause.", "people_changed"),
        ("The supplier paid the contractor.", "The contractor paid the supplier.", "sides_swapped"),
        ("The board was sued by the union.", "The union was sued by the board.", "sides_swapped"),
        ("The client calls the server.", "The server calls the client.", "sides_swapped"),
        ("Trains are faster than buses.", "Buses are faster than trains.", "sides_swapped"),
        ("I prefer tea to coffee.", "I prefer coffee to tea.", "sides_swapped"),
        ("The report was written by two students and checked by their professor.",
         "The report was written by their professor and checked by two students.", "sides_swapped"),
        ("The benefits outweigh the costs.", "The costs outweigh the benefits.", "sides_swapped"),
        ("Demand drives supply.", "Supply drives demand.", "sides_swapped"),
        ("For me, trust matters more than speed.", "For me, speed matters more than trust.", "sides_swapped"),
    ],
}

SAME = {
    "numbers": [
        ("The restore took 40 minutes.", "It took forty minutes to restore it."),
        ("The clinic saw 64 women and 58 men.", "The clinic saw 122 people: 64 women and 58 men."),
        ("Of the 800 letters, 200 came back.", "A quarter of the 800 letters came back."),
        ("Of the 800 letters, 200 came back.", "Of the 800 letters, 200 came back, a quarter of all."),
        ("The new engine needs less fuel.", "The fuel need of the new engine is lower."),
        ("One of the reasons is the price.", "The price is a reason."),
        ("The ports are 80,443 and 8080.", "The ports are 80, 443 and 8080."),
        ("The fair opens on 4 May.", "The fair opens on the fourth of May."),
        ("The app scores 7/10.", "The app scores 7 out of 10."),
        ("Use 1/2 of the dose.", "Use half of the dose."),
        ("Help is there 24/7.", "Help is there around the clock."),
        ("The two texts differ in 12 places.", "One differs from the other in 12 places."),
        ("The second pump failed.", "Pump two failed."),
    ],
    "units": [
        ("The call timed out after 1,000 ms.", "After one second, the call timed out."),
        ("The bridge is 1.5 km long.", "The bridge has a length of 1,500 metres."),
        ("Any purchase over 500 dollars needs a receipt.", "A receipt is needed for any purchase over $500."),
        ("The logs are copied every day.", "The logs are copied daily."),
        ("The link carries 40 Mbit/s.", "The link carries 40 megabits per second."),
    ],
    "who says it": [
        ("Okafor argues that small teams are faster.", "According to Okafor, small teams are faster."),
        ("Rehearsed plans work better (Lee, 2024).", "Lee (2024) found that rehearsed plans work better."),
        ("In my opinion, the logo looks cheap.", "I think the logo looks cheap."),
        ("Inspectors have warned that the dam is weak.", "Inspectors warned that the dam is weak."),
        ("Critics say that the plan is too expensive.", "Opponents say that the plan is too expensive."),
        ("Reported defects are fixed within a week.", "Defects that are reported are fixed within a week."),
        ("Rehearsed plans work better [3].", "Plans that are rehearsed work better [3]."),
        ("Most outages start with a change, says Okafor.", "According to Okafor, most outages start with a change."),
        ("We recommend that you change the password.", "Our recommendation is to change the password."),
        ("Quell found that naps help.", "Quell's study shows that naps help."),
        ("Warned of the storm, the crew stayed ashore.",
         "The crew stayed ashore, as they had been warned of the storm."),
        ("Beginners will find that the course is hard.", "The course is hard for beginners."),
        ("Newcomers will find that the course is hard.", "The course is hard for beginners."),
        ("The insurer paid the claim in May.", "In May, the insurer settled the claim."),
        ("The nurse says that the ward is full, and the doctor says that it is safe.",
         "The doctor says that the ward is safe, and the nurse says that it is full."),
        ("Past the deadline the claim is void.", "It is void after that day."),
    ],
    "names and terms": [
        ("The United Nations sent observers.", "The UN sent observers."),
        ("The ship is from Norway.", "It is a Norwegian ship."),
        ("Then the Committee met.", "The committee then met."),
        ("Use a strong lock, e.g. a padlock.", "Use a strong lock, for example a padlock."),
        ("The coin shows Rome, which ruled Malta at the time the Vandals arrived.",
         "The coin shows Rome, which ruled Malta when the Vandals arrived."),
        ("The U.S. team won.", "The US team won."),
        ("Install version 2.1.0-rc1.", "Install version 2.1.0 RC1."),
        ("All PCs are new.", "Every PC is new."),
        ("The Prime Minister resigned.", "The PM resigned."),
        ("You can enquire at the desk.", "You can inquire at the desk."),
        ("The ship is from Iceland.", "It is an Icelandic ship."),
        ("The pump was new.The seal broke.", "The pump was new. The seal broke."),
        ("The plan of J. Okafor was old.", "The plan of Okafor was old."),
        ("The prize went to Rex, who won 56 games.", "The prize was won by Rex, the winner of 56 games."),
        ("PM Okafor resigned.", "Prime Minister Okafor resigned."),
        ("It is a kind of NWOBHM.", "It is a kind of New Wave of British Heavy Metal."),
        ("Ann asked, \"Why now?\"", "Ann asked for the reason."),
        ("The guests were members Ann Lee, Bob Hall and Mia Roth.",
         "The guests were members Mia Roth, Ann Lee and Bob Hall."),
    ],
    "how sure it is": [
        ("The change may reduce the cost.", "The change might reduce the cost."),
        ("The leak is probably in the roof.", "The leak is likely to be in the roof."),
        ("It is important to note that the filter removes dust.", "The filter removes dust."),
        ("It is unlikely that the bridge will reopen.", "The bridge will probably not reopen."),
        ("It is unlikely that the bridge will reopen.", "There is little chance that the bridge will reopen."),
        ("The parcel may not arrive today.", "The parcel might not arrive today."),
        ("The shop may close in May.", "In May, the shop might close."),
        ("May is the best month for the trip.", "The best month for the trip is May."),
        ("The team may not be ready by March.", "The team might not be ready by March."),
        ("Wear gloves in the lab.", "Always wear gloves in the lab."),
    ],
    "opinions": [
        ("The committee praised the draft.", "The draft was praised by the committee."),
        ("The museum bought the map from a collector.", "A collector sold the map to the museum."),
        ("This is an impressive result.", "This is an extraordinary result."),
        ("I welcome the plan to close the street.", "I am in favour of the plan to close the street."),
        ("This time I was wrong.", "This time, the mistake was mine."),
        ("Legal copies are blue, and others are red.", "Legal copies are blue, and illegal ones are red."),
        ("The repair took about 40 minutes.", "The repair took roughly 40 minutes."),
    ],
    "negation": [
        ("The firewall does not block SSH.", "The firewall permits SSH."),
        ("The clause does not cover floods.", "The clause doesn’t cover floods."),
        ("Smoking is prohibited in the hall.", "Smoking is not allowed in the hall."),
        ("Guests may not smoke.", "Smoking is forbidden for guests."),
        ("The old model is not as fast.", "The old model is less fast."),
        ("The server did not start.", "The server failed to start."),
        ("The two reports are not different.", "The two reports are no different."),
        ("But not every member agreed.", "However, not every member agreed."),
        ("Such a delay is not usual.", "Such a delay is unusual."),
        ("The kit has no pump and no hose.", "The kit does not have a pump or a hose."),
        ("The plant is not common in Spain.", "The plant is rare in Spain."),
        ("No dog may enter the hall.", "Dogs are not allowed in the hall."),
        ("Model memory is never considered a valid source.", "Model memory is never treated as a valid source."),
        ("The shop is open on weekdays, but not at weekends.", "The shop is open on weekdays and closed at weekends."),
        ("The mill burned down in 1868. It was never rebuilt.",
         "After burning down in 1868, the mill was never built again."),
        ("Legal and illegal imports both rose.", "Both illegal and legal imports rose."),
        ("Nobody was injured in the fire.", "The fire caused no injuries."),
        ("Smoking is forbidden, and the garden is open.", "The garden is open. Smoking is not allowed."),
        ("The guard does not allow parking here.", "Parking here is forbidden."),
        ("Filming is forbidden, since the light harms the fish.",
         "The light damages the fish, so filming is forbidden."),
    ],
    "how many": [
        ("Every visitor gets a badge.", "All visitors get a badge."),
        ("Most of the seats are taken.", "The majority of the seats are taken."),
        ("The city inspects new shops.", "All shops that are new are inspected by the city."),
        ("The offer is only for members.", "The offer is limited to members."),
        ("Keep the logs for at least 90 days.", "Keep the logs for no less than 90 days."),
        ("Walking regularly may lower the risk.", "Regular walking may lower the risk."),
        ("The two studies came to the same conclusion.", "Both studies came to the same conclusion."),
        ("The library would remain open through the winter.", "The library would stay open all winter."),
        ("Only editors can delete logs.", "Logs can be deleted only by editors."),
        ("Every visitor gets a badge.", "Any visitor gets a badge."),
        ("Both sides agreed.", "Each side agreed."),
        ("Fewer visitors came this year.", "The number of visitors was lower this year."),
        ("The alarm rings only when two doors are open.", "Only two open doors at once make the alarm ring."),
        ("The gate opens only on Mondays.", "The gate only opens on Mondays."),
        ("Replies come in under an hour.", "Replies come within an hour."),
    ],
    "conditions": [
        ("You can enter if you have a ticket.", "With a ticket, you can enter."),
        ("The deposit is returned if the keys are handed in.",
         "As long as the keys are handed in, the deposit is returned."),
        ("Refunds are only possible with a receipt.", "Without a receipt, no refund is possible."),
        ("We moved 45 services without any interruption.", "We moved 45 services with no interruption."),
        ("The service ran without interruption.", "The service ran uninterrupted."),
        ("The form is valid only if it is signed.", "The form is not valid unless it is signed."),
        ("The bank was empty when the alarm rang.", "The alarm rang in an empty bank."),
        ("If the bill is not paid within 30 days, a fee is charged.",
         "A fee applies if the bill remains unpaid after 30 days."),
        ("When the company began, it had two employees.", "At the start, the firm had two employees."),
        ("When the company opened, it had two employees.", "At the start, the firm had two employees."),
        ("The shop is closed on Sunday and Monday.", "The shop is not open on Sunday or Monday."),
        ("Every laptop must be locked before it leaves the office.",
         "No laptop may leave the office unless it has been locked."),
        ("Nobody may enter the vault without a badge.", "Entering the vault without a badge is not permitted."),
    ],
    "what comes first": [
        ("Prices rose after the merger.", "After the merger, prices rose."),
        ("Back up the data before you update the server.", "Update the server after you back up the data."),
        ("The bridge was completed in 1911, three years after work started.",
         "Work on the bridge began three years before its completion in 1911."),
        ("Unplug the scanner before you install the driver.", "Unplug the scanner. Then install the driver."),
    ],
    "causes": [
        ("The leak caused the outage.", "The outage was caused by the leak."),
        ("The road was closed because of the flood.", "Because of the flood, the road was closed."),
        ("The road was closed because of the flood.", "The flood led to the closure of the road."),
        ("Thus, prices rose because of the strike.", "Prices thus rose because of the strike."),
        ("The hearing was postponed, so the witnesses went home.",
         "Because the hearing was postponed, the witnesses went home."),
        ("The court found the clause void. It therefore dismissed the claim.",
         "Having found the clause void, the court dismissed the claim."),
        ("The court ruled the clause void. It therefore dismissed the claim.",
         "Having ruled the clause void, the court dismissed the claim."),
    ],
    "obligations": [
        ("Staff must report every incident.", "Staff are required to report every incident."),
        ("You must encrypt the file.", "Encrypt the file."),
        ("You need not register.", "Registration is optional."),
        ("The training is optional.", "Staff can take the training if they like."),
        ("In the lab, you must wear gloves.", "In the lab, wear gloves."),
        ("The door cannot open.", "The door will not open."),
        ("Guests can enter after paying a fee.", "Guests can enter after paying the required fee."),
        ("Suppliers must send two samples.", "We need two samples from suppliers."),
        ("You must sign the form before you leave.", "Do not leave without signing the form."),
        ("Staff must keep the code secret.", "Staff must not share the code."),
        ("You must press the button.", "Press the button."),
        ("Please send the minutes to the board by Monday.", "The board should receive the minutes by Monday."),
        ("The cream is not suitable for babies.", "Babies should not be treated with the cream."),
        ("May staff leave early?", "Are staff allowed to leave early?"),
    ],
    "who does it": [
        ("The staff signed the form.", "The employees signed the form."),
        ("The board approved the plan.", "The plan was approved by the board."),
        ("The board is reviewing the plan.", "The board reviews the plan."),
        ("The factories supply the valves.", "The valves are supplied by the factories."),
        ("The clinic was set up by the city.", "The city set up the clinic."),
        ("I tested the valves.", "Those are the valves that I tested."),
        ("The law limits access for immigrants from the EU.", "The law limits the immigration of EU citizens."),
        ("Trains are faster than buses.", "Buses are slower than trains."),
        ("Trains are faster than buses in winter.", "In winter trains are faster than buses."),
        ("Tea is less popular than coffee.", "Coffee is more popular than tea."),
        ("The law applies to firms with more than 50 employees.",
         "Firms that employ more than 50 people are subject to the law."),
        ("The authors conclude that sleep matters more than diet.",
         "According to the authors, sleep matters more than diet."),
        ("The error occurs when two users edit the same record.",
         "Editing of one record by two users produces the error."),
        ("Users authenticate with a hardware token.", "A hardware token authenticates users."),
        ("The storm knocked out power for 3,000 homes.", "3,000 homes lost power in the storm."),
        ("The old pump leaks.", "It is the old pump that leaks."),
        ("The survey was sent to 800 homes.", "800 homes were sent the survey."),
        ("Goods were carried to the coast by mule.", "Mules carried goods to the coast."),
        ("In spring I tested the pump.", "I tested the pump in spring."),
        ("The school will refund course fees if forms are returned in May.",
         "Return forms in May and the school will pay back your course fees."),
    ],
}


@pytest.mark.parametrize("before, after, kind", [pair for pairs in CHANGED.values() for pair in pairs])
def test_a_changed_meaning_is_noticed(before, after, kind):
    found = compare_statements(before, after)
    assert kind in [finding.kind for finding in found]
    assert all(finding.sentence in before or finding.sentence in after for finding in found)


@pytest.mark.parametrize("before, after", [pair for pairs in SAME.values() for pair in pairs])
def test_a_harmless_rewording_is_not_reported(before, after):
    assert compare_statements(before, after) == []
    assert compare_statements(after, before) == []


@pytest.mark.parametrize("first, second, same", [
    ("quickly", "quick", True), ("studies", "studied", True), ("stopped", "stop", True), ("boxes", "box", True),
    ("rated", "rate", True), ("exceed", "exceeds", True), ("focus", "focused", True), ("wrote", "written", True),
    ("misunderstood", "misunderstand", True), ("apply", "app", False), ("ring", "red", False), ("supply", "supper", False),
])
def test_forms_of_one_word(first, second, same):
    assert (_stem(first) == _stem(second)) is same


def test_each_category_has_both():
    assert CHANGED.keys() == SAME.keys()


def test_reworded_sentences_without_a_common_word_are_found_by_their_place():
    before = "The report is late. Furthermore, we must delve into this tapestry. The team reached 95% of its goal."
    after = "The report is late. We must look at our progress. The team reached 95% of its goal."
    assert pair_up(before, after) == [
        ("Furthermore, we must delve into this tapestry.", "We must look at our progress.")]
    # Two went and one came, so that nobody can say which one it was.
    assert pair_up(before.replace("tapestry.", "tapestry. A robust landscape beckons."), after) == [
        ("Furthermore, we must delve into this tapestry.", ""), ("A robust landscape beckons.", ""),
        ("", "We must look at our progress.")]


@pytest.mark.parametrize("before, after, pairs", [
    # Two at different places, and one between two others.
    ("Delve into it. The dam is old. Embrace the journey.", "Look at it closely. The dam is old. Enjoy your trip.",
     [("Delve into it.", "Look at it closely."), ("Embrace the journey.", "Enjoy your trip.")]),
    ("The dam is old. Embrace the journey.", "The old dam leaks. Enjoy your trip.",
     [("The dam is old.", "The old dam leaks."), ("Embrace the journey.", "Enjoy your trip.")]),
    # A line has no place of its own.
    ("Embrace the journey.\n\n***\n\nThe dam is old.", "Enjoy your trip.\n\nThe dam is old.",
     [("Embrace the journey.", "Enjoy your trip.")]),
    # What stands there now belongs to another sentence.
    ("Embrace the journey. The dam is old. Rain fell on Monday.", "On Monday, it rained. The dam is old. Enjoy your trip.",
     [("Embrace the journey.", ""), ("Rain fell on Monday.", "On Monday, it rained."), ("", "Enjoy your trip.")]),
])
def test_the_place_of_a_reworded_sentence(before, after, pairs):
    assert sorted(pair_up(before, after)) == sorted(pairs)


def test_sentences_that_belong_together_are_compared():
    before = "The dam is old. It was built in 1920. Nobody lives below it. The council inspects it."
    after = "The council inspects it. Built in 1920, the dam is old. Three families live below it."
    assert pair_up(before, after) == [
        ("The dam is old. It was built in 1920.", "Built in 1920, the dam is old."),
        ("Nobody lives below it.", "Three families live below it."),
    ]


@pytest.mark.parametrize("before, after, expected", [
    ("The pump is new. The old valve leaks badly.", "The pump is new.",
     [("sentence_removed", "The old valve leaks badly.")]),
    ("The pump is new.", "The pump is new. The old valve leaks badly.",
     [("sentence_added", "The old valve leaks badly.")]),
    # Its figures and names are not listed again.
    ("The pump is new. Ann Lee replaced 14 valves.", "The pump is new.",
     [("sentence_removed", "Ann Lee replaced 14 valves.")]),
    ("The pump is new. Staff must check it.", "The pump is new.", [("sentence_removed", "Staff must check it.")]),
    ("The pump is new. The second site has no backup.", "The pump is new.",
     [("sentence_removed", "The second site has no backup.")]),
    ("The pump is new. That matters.", "The pump is new.", []),
    ("The pump is new. That is possible.", "The pump is new.", []),
    ("The pump is new. It may fail.", "The pump is new.", []),
    ("The old valve leaks badly. The dam is safe. Rain fell on Monday.",
     "On Monday, it rained. The dam is safe. Our garden has green apples.",
     [("sentence_removed", "The old valve leaks badly."), ("sentence_added", "Our garden has green apples.")]),
    ("So be it.", "", []),
    ("The pump is new. It cost $300.", "The pump is new.", [("number_removed", "It cost $300.")]),
])
def test_a_sentence_that_is_left_out_or_added_is_reported(before, after, expected):
    assert [(finding.kind, finding.sentence) for finding in compare_statements(before, after)] == expected


@pytest.mark.parametrize("before, after", [
    # Hashtags say nothing.
    ("The seal broke twice.", "The seal broke twice.\n\n#Maintenance #PumpDesign #Safety"),
    ("The seal broke twice.\n\n# Maintenance #PumpDesign", "The seal broke twice.\n\n#Maintenance #PumpDesign"),
    # Moved, merged and split.
    ("The pump is new. The old valve leaks badly.", "The old valve leaks badly. The pump is new."),
    ("The restore took 40 minutes. We tried it twice.", "We tried the restore twice, and it took 40 minutes."),
    ("The test must run on Monday, and Ann Lee reads the log.", "The test must run on Monday. Ann Lee reads the log."),
    ("We expect to move the archive in ninety days. The move will take roughly ninety days and costs $45.",
     "We expect to move the archive in roughly ninety days. The cost of the move is $45."),
    ("The pump failed in May 2021. The seal broke in May 2021 too.",
     "The pump failed in May 2021. The seal broke in the same month."),
    # Lists, headings, links and marks of Markdown.
    ("- Check the pump.\n- Close the valve.", "1. Check the **pump**.\n2. Close the valve."),
    ("## Why the pump failed\n\nThe seal broke.", "# Why The Pump Failed\n\nThe seal broke."),
    ("# Why The Pump Failed\n\nThe seal broke.", "# Reasons Behind The Pump Failure\n\nThe seal broke."),
    ("See [the manual](https://example.org/v1/a_b).", "See [the manual](https://example.org/v2/c_d)."),
    ("The seal broke.\n\n```\nretry(3)\n```", "The seal broke.\n\n```\nretry(5)\n```"),  # code has a check of its own
])
def test_the_place_and_the_look_of_a_sentence_do_not_matter(before, after):
    assert compare_statements(before, after) == []


@pytest.mark.parametrize("before, after, text", [
    ("Prices rose after the strike.", "Prices rose because of the strike.", '"after" became "because of".'),
    ("Prices rose. There was a strike.", "Prices rose because of a strike.",
     'Causal language "because of" was added.'),
    ("On Mondays, all staff may park here.", "On Mondays, there is a ban on parking here for all staff.",
     '"may" became "ban".'),
    ("The pump may fail.", "The pump will fail.", 'Hedge word "may" was dropped -- claim may be stronger.'),
    ("The old pump is not safe.", "The old pump is safe.",
     'The negation of "old pump safe" was dropped -- the revision may assert the opposite of the original.'),
])
def test_what_a_finding_says(before, after, text):
    assert text in [finding.text for finding in compare_statements(before, after)]
